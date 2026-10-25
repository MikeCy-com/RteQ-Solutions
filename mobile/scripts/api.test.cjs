const assert = require('node:assert/strict');
const fs = require('node:fs');
const Module = require('node:module');
const path = require('node:path');
const test = require('node:test');
const ts = require('typescript');

const sourcePath = path.resolve(__dirname, '../src/auth/api.ts');
const source = fs.readFileSync(sourcePath, 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const apiModule = new Module(sourcePath, module);
apiModule.filename = sourcePath;
apiModule.paths = Module._nodeModulePaths(path.dirname(sourcePath));
apiModule._compile(outputText, sourcePath);
const api = apiModule.exports;

const previousApiBase = process.env.EXPO_PUBLIC_API_BASE_URL;
const previousFetch = global.fetch;

test.afterEach(() => {
  if (previousApiBase === undefined) delete process.env.EXPO_PUBLIC_API_BASE_URL;
  else process.env.EXPO_PUBLIC_API_BASE_URL = previousApiBase;
  global.fetch = previousFetch;
});

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

test('sign-in normalizes email and targets the configured versioned API', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test/';
  let request;
  global.fetch = async (url, options) => {
    request = { url, options };
    return jsonResponse({ mfa_required: true, challenge: 'challenge-1' });
  };

  const result = await api.signIn('  Customer@Example.Test ', 'correct horse');

  assert.equal(request.url, 'https://api.example.test/api/v1/auth/mobile/login');
  assert.equal(request.options.method, 'POST');
  assert.equal(request.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(request.options.body), {
    email: 'customer@example.test',
    password: 'correct horse',
  });
  assert.equal(result.challenge, 'challenge-1');
});

test('MFA trims the verification code and sends remembered-device duration only when selected', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test/api/v1';
  let request;
  global.fetch = async (url, options) => {
    request = { url, options };
    return jsonResponse({ access_token: 'opaque-token' });
  };

  await api.verifyMfa('challenge-2', ' 123456 ', 60);

  assert.equal(request.url, 'https://api.example.test/api/v1/auth/mobile/mfa');
  assert.deepEqual(JSON.parse(request.options.body), {
    challenge: 'challenge-2',
    code: '123456',
    remember_device_days: 60,
  });
});

test('unconfigured and non-HTTPS API URLs fail before making a network request', async t => {
  let called = false;
  global.fetch = async () => { called = true; return jsonResponse({}); };

  await t.test('missing API origin has a clear configuration error', async () => {
    delete process.env.EXPO_PUBLIC_API_BASE_URL;
    await assert.rejects(api.currentUser('token'), error => (
      error instanceof api.MobileApiError && error.code === 'API_NOT_CONFIGURED'
    ));
  });

  await t.test('HTTP API origins are rejected', async () => {
    process.env.EXPO_PUBLIC_API_BASE_URL = 'http://api.example.test';
    await assert.rejects(api.currentUser('token'), error => (
      error instanceof api.MobileApiError && error.code === 'API_URL_INVALID'
    ));
  });

  assert.equal(called, false);
});

test('server error payloads retain safe message, status, and error code', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  global.fetch = async () => jsonResponse({ detail: { code: 'INVALID_CREDENTIALS', message: 'Check your sign-in.' } }, 401);

  await assert.rejects(api.signIn('a@example.test', 'wrong'), error => (
    error instanceof api.MobileApiError
      && error.status === 401
      && error.code === 'INVALID_CREDENTIALS'
      && error.message === 'Check your sign-in.'
  ));
});

test('network failures are classified without leaking request credentials', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  global.fetch = async () => { throw new Error('connection failed'); };

  await assert.rejects(api.signIn('a@example.test', 'secret'), error => (
    error instanceof api.MobileApiError && error.code === 'NETWORK_ERROR'
  ));
});

test('support ticket reads use the bearer session and escape path identifiers', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse([]);
  };

  await api.listSupportTickets('mobile-token');
  await api.getSupportTicket('mobile-token', 'ticket/with spaces');

  assert.equal(requests[0].url, 'https://api.example.test/api/v1/support/tickets');
  assert.equal(requests[0].options.headers.Authorization, 'Bearer mobile-token');
  assert.equal(requests[1].url, 'https://api.example.test/api/v1/support/tickets/ticket%2Fwith%20spaces');
  assert.equal(requests[1].options.headers.Authorization, 'Bearer mobile-token');
});

test('support replies are public customer messages with a retry key', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  let request;
  global.fetch = async (url, options) => {
    request = { url, options };
    return jsonResponse({ id: 'message-1' });
  };

  await api.replyToSupportTicket('mobile-token', 'ticket-1', 'Please check this.', 'mobile-message-001');

  assert.equal(request.url, 'https://api.example.test/api/v1/support/tickets/ticket-1/messages');
  assert.equal(request.options.method, 'POST');
  assert.equal(request.options.headers.Authorization, 'Bearer mobile-token');
  assert.equal(request.options.headers['Idempotency-Key'], 'mobile-message-001');
  assert.deepEqual(JSON.parse(request.options.body), { body: 'Please check this.', internal: false });
});

test('mobile support creation loads scoped account options and sends a stable retry key', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse(url.includes('/ticket-options')
      ? { vehicles: [], tools: [] }
      : url.endsWith('/support-accounts')
        ? [{ id: 'customer-1', business_name: 'Workshop', status: 'active' }]
        : { id: 'ticket-1', subject: 'Diagnostic issue', category: 'technical', priority: 'normal', status: 'open', created_at: '2026-10-24T00:00:00Z' });
  };

  const accounts = await api.listMobileSupportAccounts('mobile-token');
  const options = await api.getMobileSupportTicketOptions('mobile-token', 'customer/one');
  const ticket = await api.createMobileSupportTicket('mobile-token', {
    customer_id: accounts[0].id, subject: 'Diagnostic issue', description: 'The logger stops during connection.',
    category: 'technical', priority: 'normal', vehicle_id: 'vehicle-1', tool_id: null,
  }, 'mobile-ticket-001');

  assert.equal(accounts[0].business_name, 'Workshop');
  assert.deepEqual(options, { vehicles: [], tools: [] });
  assert.equal(ticket.id, 'ticket-1');
  assert.deepEqual(requests.map(request => [request.url, request.options.method ?? 'GET']), [
    ['https://api.example.test/api/v1/mobile/support-accounts', 'GET'],
    ['https://api.example.test/api/v1/support/ticket-options?customer_id=customer%2Fone', 'GET'],
    ['https://api.example.test/api/v1/support/tickets', 'POST'],
  ]);
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
  assert.equal(requests[2].options.headers['Idempotency-Key'], 'mobile-ticket-001');
  assert.deepEqual(JSON.parse(requests[2].options.body), {
    customer_id: 'customer-1', subject: 'Diagnostic issue', description: 'The logger stops during connection.',
    category: 'technical', priority: 'normal', vehicle_id: 'vehicle-1', tool_id: null,
  });
});

test('File Services order reads use the scoped bearer session and signed pagination cursor', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse({ items: [], next_cursor: null });
  };

  await api.listMobileFileOrders('mobile-token', 'cursor+/=');
  await api.getMobileFileOrder('mobile-token', 'order/with spaces');
  await api.listMobileFileOrderMessages('mobile-token', 'order-1');

  assert.equal(requests[0].url, 'https://api.example.test/api/v1/file-orders/page?limit=50&cursor=cursor%2B%2F%3D');
  assert.equal(requests[1].url, 'https://api.example.test/api/v1/file-orders/order%2Fwith%20spaces');
  assert.equal(requests[2].url, 'https://api.example.test/api/v1/file-orders/order-1/messages');
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
  assert.equal(api.mobileFileAssetDownloadUrl('asset/with spaces'), 'https://api.example.test/api/v1/files/asset%2Fwith%20spaces/download');
});

test('File Services messages send a stable retry key and only customer-visible message kinds', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse({ id: 'message-1' });
  };

  await api.sendMobileFileOrderMessage('mobile-token', 'order-1', 'Please update me.', 'mobile-file-message-001');
  await api.sendMobileFileOrderMessage('mobile-token', 'order-1', 'Here is the information.', 'mobile-file-message-002', 'question-1');

  assert.equal(requests[0].url, 'https://api.example.test/api/v1/file-orders/order-1/messages');
  assert.equal(requests[0].options.method, 'POST');
  assert.equal(requests[0].options.headers.Authorization, 'Bearer mobile-token');
  assert.equal(requests[0].options.headers['Idempotency-Key'], 'mobile-file-message-001');
  assert.deepEqual(JSON.parse(requests[0].options.body), { body: 'Please update me.', kind: 'message' });
  assert.equal(requests[1].options.headers['Idempotency-Key'], 'mobile-file-message-002');
  assert.deepEqual(JSON.parse(requests[1].options.body), {
    body: 'Here is the information.', kind: 'reply', reply_to_id: 'question-1',
  });
});

test('mobile notifications and delivery preferences use the signed-in portal APIs', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse(url.endsWith('/profile')
      ? { notification_preferences: { in_app: true, email: false, push: false }, email_delivery_available: true, push_delivery_available: true }
      : url.endsWith('/mobile/notifications') ? [] : { ok: true });
  };

  await api.getMobileNotificationPreferences('mobile-token');
  await api.updateMobileNotificationPreferences('mobile-token', { in_app: false });
  await api.listMobileNotifications('mobile-token');
  await api.markMobileNotificationRead('mobile-token', 'notice/one');
  await api.registerMobilePushDevice('mobile-token', { token: 'ExponentPushToken[abcdefghijklmno]', installation_id: 'rteq-install-0001', platform: 'android' });
  await api.removeMobilePushDevice('mobile-token', 'rteq-install-0001');

  assert.deepEqual(requests.map(request => [request.url, request.options.method ?? 'GET']), [
    ['https://api.example.test/api/v1/profile', 'GET'],
    ['https://api.example.test/api/v1/profile/notifications', 'PATCH'],
    ['https://api.example.test/api/v1/mobile/notifications', 'GET'],
    ['https://api.example.test/api/v1/mobile/notifications/notice%2Fone/read', 'POST'],
    ['https://api.example.test/api/v1/mobile/push/device', 'POST'],
    ['https://api.example.test/api/v1/mobile/push/device', 'DELETE'],
  ]);
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
  assert.deepEqual(JSON.parse(requests[1].options.body), { in_app: false });
  assert.deepEqual(JSON.parse(requests[4].options.body), { token: 'ExponentPushToken[abcdefghijklmno]', installation_id: 'rteq-install-0001', platform: 'android' });
  assert.deepEqual(JSON.parse(requests[5].options.body), { installation_id: 'rteq-install-0001' });
});

test('mobile wallet views use the finance-scoped account list and customer finance projection', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    return jsonResponse(url.endsWith('/mobile/wallet-accounts')
      ? [{ id: 'customer-1', business_name: 'Workshop', status: 'active', wallet_enabled: true }]
      : {
        wallet: { available: 12, reserved: 3, current_balance: 15, credited: 20, spent: 6, refunded: 1, reconciliation_required: false, conversion_rate: 1, currency: 'EUR', posting_enabled: false },
        wallet_entries: [],
        invoices: [{ id: 'invoice-1', invoice_no: 'INV-2026-000001', status: 'issued', currency: 'EUR', amount_total_minor: 12500, lines: [] }],
        credit_notes: [],
        totals_by_currency: { EUR: { invoiced_minor: 12500, paid_minor: 0, outstanding_minor: 12500, overdue_minor: 0, credit_notes_minor: 0 } },
        posting_enabled: false,
      });
  };

  const accounts = await api.listMobileWalletAccounts('mobile-token');
  const finance = await api.getMobileWalletFinance('mobile-token', 'customer/one');

  assert.equal(accounts[0].id, 'customer-1');
  assert.equal(finance.wallet.available, 12);
  assert.equal(finance.invoices[0].invoice_no, 'INV-2026-000001');
  assert.equal(finance.totals_by_currency.EUR.outstanding_minor, 12500);
  assert.equal(requests[0].url, 'https://api.example.test/api/v1/mobile/wallet-accounts');
  assert.equal(requests[1].url, 'https://api.example.test/api/v1/customers/customer%2Fone/360/finance');
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
});

test('mobile vehicle APIs use scoped account and Customer 360 endpoints', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    if (url.endsWith('/mobile/vehicle-accounts')) {
      return jsonResponse([{ id: 'customer/one', business_name: 'Workshop', status: 'active', can_write: true }]);
    }
    if (options.method === 'POST') return jsonResponse({ id: 'vehicle-1', make: 'BMW', model: 'M3' });
    if (options.method === 'PUT') return jsonResponse({ id: 'vehicle/one', make: 'BMW', model: 'M3' });
    return jsonResponse([{ id: 'vehicle-1', make: 'BMW', model: 'M3', vin: '••••••••••••1234' }]);
  };

  const accounts = await api.listMobileVehicleAccounts('mobile-token');
  const vehicles = await api.listMobileVehicles('mobile-token', accounts[0].id);
  const input = {
    record_version: 2, make: 'BMW', model: 'M3', year: 2021, engine: '3.0', transmission: 'DCT',
    fuel_type: 'petrol', ecu_identifier: 'ECU-1', tcu_identifier: 'TCU-1', technical_control_units: [],
    vin: '••••••••••••1234', license_plate: '••••1234', registration_country: 'CY', mileage_km: 64000,
    modifications: '', technical_details: 'Stage 1',
  };
  await api.createMobileVehicle('mobile-token', accounts[0].id, input);
  await api.updateMobileVehicle('mobile-token', accounts[0].id, 'vehicle/one', input);

  assert.equal(accounts[0].can_write, true);
  assert.equal(vehicles[0].vin, '••••••••••••1234');
  assert.deepEqual(requests.map(request => [request.url, request.options.method ?? 'GET']), [
    ['https://api.example.test/api/v1/mobile/vehicle-accounts', 'GET'],
    ['https://api.example.test/api/v1/customers/customer%2Fone/360/records/vehicles', 'GET'],
    ['https://api.example.test/api/v1/customers/customer%2Fone/360/records/vehicles', 'POST'],
    ['https://api.example.test/api/v1/customers/customer%2Fone/360/records/vehicles/vehicle%2Fone', 'PUT'],
  ]);
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
  assert.deepEqual(JSON.parse(requests[3].options.body), input);
});

test('mobile AI uses scoped conversations, parses completed SSE answers, and submits customer corrections', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  const requests = [];
  const assistantMessage = {
    id: 'answer-1', role: 'assistant', body: 'Use the approved guide.', status: 'complete', run_id: 'run-1',
    answer: { answer: 'Use the approved guide.', steps: [], missing_information: [] },
    sources: [{ id: 'kb:guide-1', kind: 'knowledge', title: 'Approved guide', text: 'Read the guide.' }],
  };
  global.fetch = async (url, options) => {
    requests.push({ url, options });
    if (url.endsWith('/ask')) {
      return new Response(`event: context\ndata: {}\n\nevent: done\ndata: ${JSON.stringify({ message: assistantMessage, can_escalate: false })}\n\n`, {
        status: 200, headers: { 'Content-Type': 'text/event-stream' },
      });
    }
    if (url.endsWith('/ai/status')) return jsonResponse({ enabled: true, mode: 'knowledge_only' });
    if (url.endsWith('/ai/customers')) return jsonResponse([{ id: 'customer-1', name: 'Workshop' }]);
    if (url.endsWith('/ai/conversations')) return jsonResponse({ id: 'conversation-1' });
    return jsonResponse({ id: 'draft-1', status: 'draft' });
  };

  const status = await api.getMobileAiStatus('mobile-token');
  const customers = await api.listMobileAiCustomers('mobile-token');
  const conversation = await api.createMobileAiConversation('mobile-token', customers[0].id, 'en');
  const answer = await api.askMobileAiConversation('mobile-token', 'conversation/one', 'How do I start?', 'en');
  await api.proposeMobileAiCorrection('mobile-token', 'conversation/one', 'answer/one', {
    title: 'Corrected approved guide', category: 'support', content: 'Use the updated approved guide.',
    language: 'en', reason: 'The answer points to an outdated procedure.', customer_id: 'customer-1',
  });

  assert.equal(status.mode, 'knowledge_only');
  assert.equal(conversation.id, 'conversation-1');
  assert.equal(answer.message.id, 'answer-1');
  assert.equal(requests[3].url, 'https://api.example.test/api/v1/ai/conversations/conversation%2Fone/ask');
  assert.equal(requests[3].options.headers.Accept, 'text/event-stream');
  assert.equal(requests[3].options.headers.Authorization, 'Bearer mobile-token');
  assert.deepEqual(JSON.parse(requests[3].options.body).question, 'How do I start?');
  assert.equal(requests[4].url, 'https://api.example.test/api/v1/ai/conversations/conversation%2Fone/messages/answer%2Fone/correction');
  assert.equal(requests[4].options.headers.Authorization, 'Bearer mobile-token');
  assert.deepEqual(JSON.parse(requests[4].options.body), {
    title: 'Corrected approved guide', category: 'support', content: 'Use the updated approved guide.',
    language: 'en', reason: 'The answer points to an outdated procedure.', customer_id: 'customer-1',
    visibility: 'customer_specific',
  });
});

test('mobile AI escalation is an explicit confirmed request with reviewed fields', async () => {
  process.env.EXPO_PUBLIC_API_BASE_URL = 'https://api.example.test';
  let request;
  global.fetch = async (url, options) => {
    request = { url, options };
    return jsonResponse({ ticket_id: 'ticket-1', ticket_no: 'SUP-1', assignment: 'assigned' });
  };

  const result = await api.escalateMobileAiAnswer('mobile-token', 'run/one', {
    subject: 'Need technical help', description: 'Please review this issue.',
  });

  assert.equal(result.ticket_id, 'ticket-1');
  assert.equal(request.url, 'https://api.example.test/api/v1/ai/runs/run%2Fone/escalate');
  assert.equal(request.options.headers.Authorization, 'Bearer mobile-token');
  assert.deepEqual(JSON.parse(request.options.body), {
    confirmed: true, subject: 'Need technical help', description: 'Please review this issue.',
  });
});

