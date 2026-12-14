'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const filename = path.resolve(__dirname, '../src/ui/customer-navigation.ts');
const result = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } });
const moduleValue = { exports: {} };
vm.runInNewContext(result.outputText, { module: moduleValue, exports: moduleValue.exports });
const { customerTabs, customerMenu, selectedCustomerTab } = moduleValue.exports;
const plain = value => JSON.parse(JSON.stringify(value));
const business = { account_type: 'business', business_approval_state: 'approved' };

test('Full account has at most five bottom destinations and profile is not a menu button', () => {
  assert.deepEqual(plain(customerTabs(business).map(t => t.id)), ['home','shop','files','assistant','more']);
  for (const account of [business, {}, {account_type:'individual'}, {account_type:'business',business_approval_state:'pending'}]) {
    assert.ok(customerTabs(account).length <= 5);
    assert.equal(new Set(customerTabs(account).map(t => t.href)).size, customerTabs(account).length);
  }
});
test('Individual and pending accounts do not gain business service shortcuts', () => {
  for (const account of [{account_type:'individual'}, {account_type:'business',business_approval_state:'pending'}]) {
    assert.ok(!customerTabs(account).some(t => t.id === 'files'));
    assert.ok(!customerMenu(account).some(t => ['wallet','support','vehicles'].includes(t.id)));
  }
});
test('Invoices are immediately followed by Settings; no duplicate editor or profile menu', () => {
  const menu = customerMenu(business);
  assert.equal(menu[menu.findIndex(t=>t.id==='invoices')+1].id, 'settings');
  assert.ok(customerMenu({account_type:'individual'}).some(t=>t.id==='invoices'));
  assert.ok(!customerMenu({account_type:'business',business_approval_state:'pending'}).some(t=>t.id==='invoices'));
});
test('Deep links select their original parent without breaking existing routes', () => {
  assert.equal(selectedCustomerTab('/files/order-1', business),'files');
  assert.equal(selectedCustomerTab('/shop', business),'shop');
  for (const route of ['/support/ticket-1','/notifications','/profile','/settings','/invoices']) {
    assert.equal(selectedCustomerTab(route,business),'more');
  }
  assert.equal(selectedCustomerTab('/shopkeeper',business),'more');
});
test('Every bottom and More destination is a real Expo route', () => {
  for (const item of [...customerTabs(business),...customerMenu(business),{href:'/profile'}]) {
    const route = path.resolve(__dirname,'../src/app/(app)',item.href.slice(1));
    assert.ok(fs.existsSync(route+'.tsx') || fs.existsSync(path.join(route,'index.tsx')),item.href);
  }
});
