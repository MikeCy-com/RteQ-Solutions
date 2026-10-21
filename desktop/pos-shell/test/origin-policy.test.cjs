const test = require('node:test');
const assert = require('node:assert/strict');
const { secureServerOrigin, verifiedUpdateUrl } = require('../origin-policy.cjs');

test('production server is limited to the RTEQ HTTPS origin', () => {
  assert.equal(secureServerOrigin('https://app.rteqsolutions.com/workspace/pos'), 'https://app.rteqsolutions.com');
  assert.equal(secureServerOrigin('https://rteqsolutions.com'), 'https://rteqsolutions.com');
  assert.equal(secureServerOrigin('http://app.rteqsolutions.com'), null);
  assert.equal(secureServerOrigin('https://rteqsolutions.com.attacker.test'), null);
  assert.equal(secureServerOrigin('https://rteqsolutions.com:444'), null);
  assert.equal(secureServerOrigin('https://user:secret@rteqsolutions.com'), null);
});

test('localhost is accepted only for explicitly enabled development', () => {
  assert.equal(secureServerOrigin('http://localhost:3000', false), null);
  assert.equal(secureServerOrigin('http://localhost:3000', true), 'http://localhost:3000');
  assert.equal(secureServerOrigin('http://127.0.0.1:8000', true), 'http://127.0.0.1:8000');
  assert.equal(secureServerOrigin('http://192.168.1.10:8000', true), null);
});

test('update feed must be an approved RTEQ HTTPS URL without query or credentials', () => {
  assert.equal(verifiedUpdateUrl('https://updates.rteqsolutions.com/pos'), 'https://updates.rteqsolutions.com/pos');
  assert.equal(verifiedUpdateUrl('http://updates.rteqsolutions.com/pos'), '');
  assert.equal(verifiedUpdateUrl('https://updates.rteqsolutions.com.attacker.test/pos'), '');
  assert.equal(verifiedUpdateUrl('https://updates.rteqsolutions.com/pos?token=secret'), '');
});
