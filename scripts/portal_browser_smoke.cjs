// Production bundle, ephemeral Chromium and synthetic responses only.
// All browser requests are intercepted. No external server or customer data.
'use strict';
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const origin = 'https://rteq.invalid';
const build = path.resolve(__dirname, '../frontend/build');
// Catch a return to eager loading. These are compressed asset sizes, not page timings.
function checkEntrySizes(){
  const {entrypoints}=JSON.parse(fs.readFileSync(path.join(build,'asset-manifest.json'),'utf8'));
  for(const [suffix,limit] of [['.js',270000],['.css',70000]]){
    const assets=entrypoints.filter(file=>file.endsWith(suffix));
    assert.ok(assets.length>0,'Missing entry assets for '+suffix);
    const bytes=assets.reduce((sum,file)=>{
      const asset=path.resolve(build,file.replace(/^[/]+/,''));
      assert.ok(asset.startsWith(build+path.sep));
      return sum+require('node:zlib').gzipSync(fs.readFileSync(asset)).length;
    },0);
    console.log('Initial '+suffix+' transfer budget',bytes,'gzip bytes of',limit);
    assert.ok(bytes<=limit,'Review the initial bundle before raising the '+suffix+' budget');
  }
}
const car = {id:'truck', make:'DAF', model:'XF', year:2020};
const make = {id:'daf', name:'DAF', slug:'daf', status:'active', vehicle_types:['truck']};
const config = {
  brand:{name:'RTEQ',accent:'#108070'}, labels:{en:{}},admin_nav:[],
  portal_nav:['vehicles','tools','support'].map(id=>({id,label_key:id,icon:'car',path:'/portal/'+id,visible:true})),
};
const customer = {id:'sample',name:'Test Workshop',roles:['customer'],account_type:'business',
  business_approval_state:'approved', customer_ids:['shop'],permissions:['self.read','self.write']};
const admin = {id:'reviewer', name:'Test Reviewer',roles:['super_admin'],
  permissions:['tuning.catalog.read','tuning.catalog.manage']};
function respond(url,staff) {
  const endpoint=url.pathname.slice('/api/v1'.length);
  switch(endpoint) {
    case '/public/config': return config;
    case '/auth/session': return {user:staff?admin:customer};
    case '/shop/saved-cart': return {tag:'test',items:[{product_id:'adapter',quantity:1}],idle:true};
    case '/shop/device-matches/shop': return [{id:'adapter',title:{en:'Workshop adapter'},slug:'adapter',tools:['Tool active']}];
    case '/support/request-accounts': return [{id:'shop',name:'Test Workshop'}];
    case '/support/ticket-options': return {vehicles:[car],tools:['missing','expired','active'].map(id=>({id,name:'Tool '+id}))};
    case '/support/tool-coverage': return {state:url.searchParams.get('tool_id'),ends_at:'2032-05-01'};
    case '/customers/shop/360/records/vehicles': return [car];
    case '/garage/shop/overview': {
      const match=url.searchParams.get('branch')==='East' && url.searchParams.get('due')==='overdue';
      return {can_write:false,branches:['East','West'],total:match?1:0,open_jobs:match?
        [{id:'one',title:'Inspection due',status:'working',branch:'East',due:'2020-03-10'}]:[]};
    }
    case '/garage/shop/vehicles/truck': return {jobs:[],tickets:[],orders:[]};
    case '/garage/shop/renewals': return {items:[{id:'lic',name:'Workshop cover',kind:'support-licenses',state:'active',ends_at:'2032-05-01'}]};
    case '/tuning-catalog/browse/makes': return {items:[make],total:1,page_size:50,related:{}};
    case '/tuning-catalog/browse/models': return {items:[{id:'xf',name:'XF',slug:'xf',status:'active',make_id:'daf',vehicle_types:['truck']}],total:1,page_size:50,related:{makes:[make]}};
    default: return [];
  }
}
async function smoke(browser,width,staff) {
  const context=await browser.newContext({viewport:{width,height:880},serviceWorkers:'block',locale:'en-GB'});
  const page=await context.newPage();
  const faults=[],writes=[];
  page.setDefaultTimeout(9000);
  page.on('pageerror',error=>faults.push(error.message));
  await context.route('**/*',async route=>{
    const req=route.request(), url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(req.method()!=='GET'){
      writes.push(req.method()+' '+url.pathname);
      return route.fulfill({status:405,json:{}});
    }
    if(url.pathname.startsWith('/api/v1/'))return route.fulfill({json:respond(url,staff)});
    const file=path.resolve(build,req.resourceType()==='document'?'index.html':'.'+url.pathname);
    if(!file.startsWith(build+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())
      return route.fulfill({status:404,body:''});
    return route.fulfill({path:file});
  });
  const test=id=>page.getByTestId(id);
  const visit=async pathname=>{
    await page.goto(origin+pathname,{waitUntil:'domcontentloaded'});
    assert.equal(new URL(page.url()).origin,origin);
  };
  try {
    if(staff) {
      await visit('/workspace/files/vehicles');
      const database=test('tuning-vehicle-database');
      await database.getByText('Engine codes and sources',{exact:true}).click();
      await database.getByLabel('Engine code search').fill('D2676');
      await database.getByText('MAN TGX',{exact:true}).waitFor();
      await database.getByText('Engine codes and sources',{exact:true}).click();
      await database.getByLabel('Vehicle type',{exact:true}).selectOption('truck');
      await test('add-child-daf').click();
      await page.getByText('Add model',{exact:true}).first().waitFor();
      assert.equal(await page.locator('.vehicle-picker select').inputValue(),'daf');
      assert.deepEqual(await page.locator('.tuning-catalog-form select[multiple]').evaluate(
        select=>Array.from(select.selectedOptions,option=>option.value)),['truck']);
      await visit('/workspace/files/vehicles');
      await test('tuning-catalog-import').click();
      await page.getByText(/CSV columns for up to 500/).waitFor();
      console.log(width,'staff catalogue, parent, category and import dialog passed');
    } else {
      await visit('/portal/support');
      const reminder=test('cart-recovery');
      assert.equal(await reminder.getByRole('link').getAttribute('href'),'/cart');
      await reminder.getByRole('button',{name:'Later'}).click();
      assert.equal(await reminder.count(),0);
      await test('new-ticket-button').click();
      const tool=test('ticket-tool'), subject=test('ticket-subject');
      for(const [state,message] of [['missing',/do not have a support licence/],['expired',/has expired/]]){
        await tool.selectOption(state);
        await page.getByText(message).first().waitFor();
        assert.equal(await subject.count(),0);
      }
      await tool.selectOption('active');
      await subject.fill('Synthetic request');
      await tool.selectOption('expired');
      await page.getByText(/has expired/).first().waitFor();
      assert.equal(await subject.count(),0);
      await tool.selectOption('active');
      await subject.waitFor();
      assert.equal(await subject.inputValue(),'');
      await visit('/portal/vehicles');
      await page.getByLabel('Branch',{exact:true}).selectOption('East');
      await page.getByLabel('Due date filter').selectOption('overdue');
      await page.getByText('Inspection due',{exact:true}).waitFor();
      await test('c360-vehicles-truck').getByRole('button',{name:'Jobs & service history'}).click();
      const support=page.getByRole('link',{name:'Request support',exact:true});
      await support.waitFor();
      assert.equal(await page.getByRole('button',{name:/Add job/}).count(),0);
      await support.click();
      await tool.selectOption('active');
      await subject.waitFor();
      assert.equal(await test('ticket-vehicle').inputValue(),'truck');
      await visit('/portal/tools');
      assert.equal(await test('device-matches').getByRole('link').getAttribute('href'),'/products/adapter');
      await test('renewals').getByRole('link',{name:/Request renewal/}).click();
      await subject.waitFor();
      assert.equal(await test('ticket-category').inputValue(),'sales');
      assert.match(await subject.inputValue(),/Workshop cover/);
      console.log(width,'support coverage changes, read-only garage, vehicle context and renewal passed');
    }
    assert.deepEqual(writes,[]);
    assert.deepEqual(faults,[]);
  } catch(error) {
    console.error('Synthetic page',width,page.url(),faults,writes,(await page.locator('body').innerText()).slice(0,500));
    throw error;
  } finally {await context.close();}
}
(async()=>{
  checkEntrySizes();
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    for(const width of [1440,390])for(const staff of [false,true])await smoke(browser,width,staff);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
