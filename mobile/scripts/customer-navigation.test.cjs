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
const individual = { account_type: 'individual' };
const pending = { account_type: 'business', business_approval_state: 'pending' };

test('Native primary tabs prioritize Support instead of Shop for full accounts', () => {
  assert.deepEqual(plain(customerTabs(business).map(t => t.id)), ['home','support','files','assistant','more']);
  assert.deepEqual(plain(customerTabs(individual).map(t => t.id)), ['home','assistant','more']);
  assert.deepEqual(plain(customerTabs(pending).map(t => t.id)), ['home','assistant','more']);
  for (const account of [business, {}, individual, pending]) {
    assert.ok(customerTabs(account).length <= 5);
    assert.equal(new Set(customerTabs(account).map(t => t.href)).size, customerTabs(account).length);
  }
});
test('My Shop moves into More and remains available to every customer account type', () => {
  for (const account of [business, individual, pending]) {
    const shop = customerMenu(account).find(item => item.id === 'shop');
    assert.ok(shop);
    assert.equal(shop.href, '/shop');
    assert.equal(shop.en, 'My Shop');
    assert.equal(shop.el, 'Το κατάστημά μου');
  }
  assert.ok(!customerMenu(business).some(item => item.id === 'support'));
});
test('Limited accounts do not gain business service shortcuts', () => {
  for (const account of [individual, pending]) {
    assert.ok(!customerTabs(account).some(t => ['support','files'].includes(t.id)));
    assert.ok(!customerMenu(account).some(t => ['wallet','vehicles'].includes(t.id)));
  }
});
test('Invoices are immediately followed by Settings; no duplicate editor or profile menu', () => {
  const menu = customerMenu(business);
  assert.equal(menu[menu.findIndex(t=>t.id==='invoices')+1].id, 'settings');
  assert.ok(customerMenu(individual).some(t=>t.id==='invoices'));
  assert.ok(!customerMenu(pending).some(t=>t.id==='invoices'));
});
test('Deep links select the correct primary tab or More without breaking routes', () => {
  assert.equal(selectedCustomerTab('/files/order-1', business),'files');
  assert.equal(selectedCustomerTab('/support/ticket-1', business),'support');
  assert.equal(selectedCustomerTab('/assistant', business),'assistant');
  assert.equal(selectedCustomerTab('/shop', business),'more');
  for (const route of ['/notifications','/profile','/settings','/invoices','/more']) {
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
test('More is a full-screen tile grid with an explicit close action and replace navigation', () => {
  const more = fs.readFileSync(path.resolve(__dirname,'../src/app/(app)/more.tsx'),'utf8');
  const chrome = fs.readFileSync(path.resolve(__dirname,'../src/ui/CustomerChrome.tsx'),'utf8');
  assert.match(more,/SafeAreaView/);
  assert.match(more,/customer-more-close/);
  assert.match(more,/aspectRatio:\s*1/);
  assert.match(more,/router\.replace\(item\.href/);
  assert.match(chrome,/const moreOpen = pathname === '\/more'/);
  assert.match(chrome,/!moreOpen && <SafeAreaView/);
  assert.match(chrome,/!keyboard && !moreOpen/);
});
