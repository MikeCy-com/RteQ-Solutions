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
