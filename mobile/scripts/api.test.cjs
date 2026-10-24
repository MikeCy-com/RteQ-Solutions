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
      ? { notification_preferences: { in_app: true, email: false }, email_delivery_available: true }
      : url.endsWith('/mobile/notifications') ? [] : { ok: true });
  };

  await api.getMobileNotificationPreferences('mobile-token');
  await api.updateMobileNotificationPreferences('mobile-token', { in_app: false });
  await api.listMobileNotifications('mobile-token');
  await api.markMobileNotificationRead('mobile-token', 'notice/one');

  assert.deepEqual(requests.map(request => [request.url, request.options.method ?? 'GET']), [
    ['https://api.example.test/api/v1/profile', 'GET'],
    ['https://api.example.test/api/v1/profile/notifications', 'PATCH'],
    ['https://api.example.test/api/v1/mobile/notifications', 'GET'],
    ['https://api.example.test/api/v1/mobile/notifications/notice%2Fone/read', 'POST'],
  ]);
  assert.ok(requests.every(request => request.options.headers.Authorization === 'Bearer mobile-token'));
  assert.deepEqual(JSON.parse(requests[1].options.body), { in_app: false });
});
