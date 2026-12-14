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
  brand:{name:'RTEQ',accent:'#108070'}, content:{en:{}},labels:{en:{}},admin_nav:[],
  portal_nav:['vehicles','tools','support','profile','remote'].map(id=>({id,label_key:id,icon:'car',path:'/portal/'+id,visible:true})),
};
const customer = {id:'sample',name:'Test Workshop',roles:['customer'],account_type:'business',
  business_approval_state:'approved', customer_ids:['shop'],permissions:['self.read','self.write']};
const admin = {id:'reviewer', name:'Test Reviewer',roles:['super_admin'],
  permissions:['tuning.catalog.read','tuning.catalog.manage','operations.alerts.read']};
function respond(url,staff,account) {
  const endpoint=url.pathname.slice('/api/v1'.length);
  switch(endpoint) {
    case '/system-status': return {
      state:staff?'warning':'operational',at:new Date().toISOString(),stale:false,operations:false,
      security:{email:true,mfa:false,recovery:false,session:false},
      services:{shop:{state:'operational',reason:'ok',ms:22},...(staff?{seo:{state:'warning',reason:'noindex',ms:11}}:{})}
    };
    case '/system-status/history': {
      const day=url.searchParams.get('day'),first=day+'T02:00:00Z',last=day+'T02:01:00Z';
      return {day,first,last,samples:2,operational:1,gaps:[],incidents:[
        {key:'shop',state:'warning',reason:'slow',from:first,last:first,until:last,resolved:true}]};
    }
    case '/public/config': return config;
    case '/admin/operational-health': return {services:{},counters:{},queues:{},generated_at:'2026-03-01'};
    case '/admin/editor-overview': return {counts:{products:1},checked:'2026-03-01'};
    case '/admin/quality-report': return {checked_at:'2026-03-01',sections:{
      lookup:{ms:1,value:true},devices:{ms:5,value:{groups:0,examples:[]}},
      answers:{ms:3,value:{scores:{assistant:{correct:2,incorrect:1,unanswered:1}},
        gaps:[{topic:'general',reason:'unanswered',chat:'sample-chat',at:'2026-03-01'}]}}
    }};
    case '/auth/session': return {user:account || (staff?admin:customer)};
    case '/account/website-chats':return {conversations:[{id:'sample-chat',status:'human'}]};
    case '/staff/website-chats':return [{id:'sample-chat',name:'Sample visitor',status:'waiting_agent'}];
    case '/staff/website-chats/sample-chat':
    case '/account/website-chats/sample-chat':{
      const chat={id:'sample-chat',name:'Sample visitor',status:staff?'waiting_agent':'human',assignment_revision:0};
      if(url.searchParams.get('before')==='turn-1')
        return {chat,has_earlier:false,messages:[{id:'first',role:'user',body:'Earlier question'}]};
      return {chat,has_earlier:true,messages:Array.from({length:180},(_,i)=>({
        id:'turn-'+(i+1),created_at:'2026-03-01T10:00:00Z',role:i===179?'agent':'user',body:i===179?'Latest reply':'Turn '+i
      }))};
    }
    case '/shop/saved-cart': return {tag:'test',items:[{product_id:'adapter',quantity:1}],idle:true};
    case '/shop/device-matches/shop': return [{id:'adapter',title:{en:'Workshop adapter'},slug:'adapter',tools:['Tool active']}];
    case '/support/request-accounts': return [{id:'shop',name:'Test Workshop'}];
    case '/support/tickets': return [{id:'existing',customer_id:'shop',tool_id:'active',ticket_no:'RT-EXAMPLE',subject:'Connection help',
      customer_name:'Test Workshop',status:'working',priority:'normal',created_at:'2026-03-01'}];
    case '/remote/access': return {request:['shop'],consent:['shop']};
    case '/remote/requests': return [{id:'review',customer_id:'shop',ticket_no:'RT-EXAMPLE',ticket_id:'existing',device_name:'Workshop PC',
      state:'awaiting_consent',mode:'attended',purpose:'Check connection'}];
    case '/customers/shop/360/endpoints': return [{id:'pc',name:'Workshop PC',tool_id:'active'},{id:'other',name:'Other device',tool_id:'expired'}];
    case '/support/ticket-options': return {vehicles:[car],tools:['missing','expired','active'].map(id=>({
      id,name:'Tool '+id,brand:'Example',sku:'SKU-'+id,serial_hint:id==='active'?'••••8472':'••••1234'}))};
    case '/support/tool-coverage': {
      const state=url.searchParams.get('tool_id');
      return {state,ends_at:'2032-05-01',open_requests:state==='active'?
        [{id:'existing',ticket_no:'RT-EXAMPLE',subject:'Connection help',status:'working'}]:[]};
    }
    case '/customers/shop/360/records/tools': return [{id:'expired',name:'Tool expired',status:'active',support_license_status:'expired'}];
    case '/customers/shop/360/records/vehicles': return [car];
    case '/garage/shop/overview': {
      const match=url.searchParams.get('branch')==='East' && url.searchParams.get('due')==='overdue';
      return {can_write:false,branches:['East','West'],total:match?1:0,open_jobs:match?
        [{id:'one',title:'Inspection due',status:'working',branch:'East',due:'2020-03-10'}]:[]};
    }
    case '/garage/shop/vehicles/truck': return {jobs:[],tickets:[],orders:[]};
    case '/portal/account-activity':return {events:[{kind:'order',id:'purchase',at:'2026-03-01',name:'Order 42'}],
      downloads:[{kind:'document',id:'manual',title:'Reader manual.pdf'}]};
    case '/portal/device-accounts':return [
      {id:'shop',name:'Test Workshop',tools:true,licences:true,support:true},
      {id:'second',name:'Second account',tools:false,licences:true,support:false}];
    case '/portal/licence-renewals':return {items:url.searchParams.get('customer_id')==='shop'?
      [{id:'lic',name:'Workshop cover',kind:'support-licenses',state:'active',ends_at:'2032-05-01',
        device_bound:true,tool_id:'active',tool_name:'Tool active',estimate:{amount_minor:12500,currency:'EUR'}}]:[]};
    case '/tuning-catalog/browse/makes': return {items:[make],total:1,page_size:50,related:{}};
    case '/tuning-catalog/browse/models': return {items:[{id:'xf',name:'XF',slug:'xf',status:'active',make_id:'daf',vehicle_types:['truck']}],total:1,page_size:50,related:{makes:[make]}};
    default: return [];
  }
}
// Validate a real worker registration and generated PNGs on the isolated
// GitHub runner. Only explicitly named application assets can be read.
async function workerSmoke(browser,manifest){
 const assets=new Map([['/manifest.json','application/manifest+json'],['/rteq-sw.js','text/javascript'],
  ...manifest.icons.map(icon=>[icon.src,'image/png']),['/brand/rteq-180.png','image/png']]);
 let attempts=0;
 const server=require('node:http').createServer((req,res)=>{
  if(req.url==='/')return res.writeHead(200,{'Content-Type':'text/html'}).end('<!doctype html><link rel="manifest" href="/manifest.json"><title>Worker test</title>');
  // A worker can have a separate network context from the offline tab.
  if(req.url==='/app')return req.socket.destroy();
  if(req.url==='/workspace'){
   if(++attempts===1)return res.writeHead(404,{'Content-Type':'text/plain'}).end('404 page not found');
   return res.writeHead(200,{'Content-Type':'text/html'}).end('<main>Recovered</main>');
  }
  if(req.url==='/portal')return res.writeHead(502).end('Private upstream detail');
  if(req.url==='/login')return res.writeHead(403,{'Content-Type':'text/html'}).end('Access denied');
  if(req.url==='/shop')return res.writeHead(503,{'Content-Type':'text/html'}).end('Store unavailable');
  if(!assets.has(req.url))return res.writeHead(404).end();
  res.writeHead(200,{'Content-Type':assets.get(req.url)}).end(fs.readFileSync(path.join(build,req.url)));
 });
 await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve));
 const base='http://127.0.0.1:'+server.address().port;
 const context=await browser.newContext();
 try{
  const page=await context.newPage();
  page.setDefaultTimeout(9000);
  await page.goto(base);
  const sizes=await page.evaluate(async()=>{
   const metadata=await (await fetch(document.querySelector('link[rel=manifest]').href)).json();
   const dimensions=[];
   for(const src of [...metadata.icons.map(i=>i.src),'/brand/rteq-180.png']){
    const img=new Image();img.src=src;await img.decode();
    dimensions.push([img.naturalWidth,img.naturalHeight]);
   }
   await navigator.serviceWorker.register('/rteq-sw.js',{scope:'/'});
   await navigator.serviceWorker.ready;
   return dimensions;
  });
  assert.deepEqual(sizes,[[192,192],[512,512],[512,512],[180,180]]);
  await page.reload();
  assert.ok(await page.evaluate(()=>Boolean(navigator.serviceWorker.controller)));
  const recovered=await page.goto(base+'/workspace');
  assert.equal(recovered.status(),200);
  assert.equal(attempts,2);
  assert.equal(await page.locator('main').innerText(),'Recovered');
  const unavailable=await page.goto(base+'/portal');
  assert.equal(unavailable.status(),503);
  assert.equal(unavailable.headers()['cache-control'],'no-store');
  assert.match(await page.locator('main').innerText(),/temporarily unavailable/);
  assert.equal((await page.goto(base+'/login')).status(),403);
  const store=await page.goto(base+'/shop');
  assert.equal(store.fromServiceWorker(),false);
  assert.equal(await page.locator('body').innerText(),'Store unavailable');
  await context.setOffline(true);
  const res=await page.goto(base+'/app');
  assert.equal(res.status(),503);
  assert.equal(res.fromServiceWorker(),true);
  assert.equal(await page.locator('a').getAttribute('href'),'/app');
  assert.deepEqual(await page.evaluate(()=>caches.keys()),[]);
  console.log('Chrome decoded all four RteQ launcher icons and returned a private-data-free offline retry');
 }finally{
  await context.close();
  server.close();
 }
}

async function smoke(browser,width,staff,launch='',account=null,shopCase='') {
  const product={id:'reader',slug:'reader',path:'/products/reader',sku:'RQ-1234',title:{en:'Phoenix 4 Channel Oscilloscope'},
    brand:'Example',description:{en:'Workshop diagnostic tool with four channels and recording.'},price_minor:14000,
    purchase_mode:'purchase',currency:'EUR',product_type:'physical',availability:{tracked:true,status:'in_stock'}};
  const requests=[];
  const context=await browser.newContext({viewport:{width,height:880},serviceWorkers:'block',locale:'en-GB'});
  if(launch==='ios')await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
  const page=await context.newPage();
  const faults=[],writes=[];
  page.setDefaultTimeout(9000);
  page.on('pageerror',error=>faults.push(error.message));
  await context.route('**/*',async route=>{
    const req=route.request(), url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(shopCase&&url.pathname.startsWith('/api/v1/')){
      const path=url.pathname.slice('/api/v1'.length);
      const data={
        '/auth/session':{user:shopCase==='guest'?null:shopCase==='individual'?{...customer,account_type:'individual',business_approval_state:'not_required'}:{...customer,customer_ids:['a','b']},csrf:'synthetic'},
        '/shop/portal/overview':{mode:'combined',personalized:true,products:[{...product,reason:'team'}]},
        '/shop/portal/catalogue':{products:[product],more:false},
        '/portal/wallet-accounts':[{id:'a',name:'Example A',can_fund:false},{id:'b',name:'Example B',can_fund:true}],
        '/wallet/a':{available:93,reserved:7,entries:[{id:'one',type:'credit',amount_tokens:100,reference_id:'fund-01'}]},
        '/wallet/b':{available:25,reserved:0,entries:[],funding_requests:[{id:'two',amount_tokens:10,status:'pending'}]},
        '/shop/customer/orders':[{id:'test',payment_status:'paid',items:[{title:'Reader',sku:'RQ-1234',quantity:1}]}],
        '/shop/customer/returns':[],
        '/profile/business':{countries:['CY'],accounts:[{id:'shop',state:'not_required',can_apply:true}]},
        '/auth/profile':{details:{name:'Example',country_code:'CY'}},
        '/auth/profile/options':{countries:[],timezones:[],languages:['en','el']},
        '/public/content/products/reader':product,
        '/public/content/products':[product],'/public/shop-presentation':{columns:3},'/public/chat/config':{enabled:false},
        '/payments/checkout-options':{enabled:true,shipping_countries:['CY']},
        '/shop/saved-cart':{items:[{product_id:'reader',quantity:1}],tag:'example'},
        '/payments/checkout-accounts':[{id:'a',name:'Personal'},{id:'b',name:'Business'}],
      };
      if(req.method()==='GET'&&Object.hasOwn(data,path))return route.fulfill({json:data[path]});
      if(req.method()==='POST'&&['/shop/quote','/payments/quote','/payments/shipping-quote'].includes(path)){
        const payload=req.postDataJSON();
        requests.push([path,payload.customer_id]);
        return route.fulfill({json:path==='/payments/shipping-quote'?
          {options:[{id:'one',name_en:'Courier',shipping_minor:500}],settings_revision:1,currency:'EUR'}:
          {items:[{...product,product_id:'reader',quantity:1,title:product.title.en,title_localized:product.title}],
           subtotal_minor:14000,currency:'EUR'}});
      }
    }
    if(launch&&url.pathname==='/api/v1/auth/session'&&launch==='guest')
      return route.fulfill({status:401,json:{detail:'Sign in'}});
    if(launch&&url.pathname==='/api/v1/operations/dashboard-visit'&&req.method()==='POST')
      return route.fulfill({json:null});
    if(launch&&url.pathname==='/api/v1/operations')return route.fulfill({json:{wallet:{available:0}}});
    if(req.method()!=='GET'){
      writes.push(req.method()+' '+url.pathname);
      return route.fulfill({status:405,json:{}});
    }
    if(url.pathname.startsWith('/api/v1/'))return route.fulfill({json:respond(url,staff,account)});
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
    if(shopCase){
      if(shopCase==='individual'){
        await visit('/portal');
        await test('portal-recommendations').waitFor();
        await test('portal-product-reader').waitFor();
        assert.equal(await test('workspace-view-website').count(),0);
        assert.equal(await test('portal-shop-link').getAttribute('href'),'/portal/shop');
        assert.equal(await test('portal-product-reader').locator('h3 a').getAttribute('href'),'/portal/shop/products/reader');
        await visit('/portal/shop');
        await test('portal-product-reader').waitFor();
        assert.ok(await test('portal-product-reader').evaluate(el=>el.getBoundingClientRect().right<=innerWidth+1));
        await test('portal-product-reader').locator('h3 a').click();
        await test('public-detail-back').waitFor();
        assert.equal(await test('public-detail-back').getAttribute('href'),'/portal/shop');
        assert.equal(await test('public-detail-back').locator('svg.lucide-arrow-left').count(),1);
        await visit('/portal/shop/cart');
        await test('cart-account').waitFor();
        await visit('/portal/profile');
        await page.getByText('Business Details',{exact:true}).click();
        await test('business-details').waitFor();
        assert.ok(await test('business-details').locator('form input[autocomplete="organization"]').isVisible());
        await visit('/portal/tools');
        await test('portal-recommendations').waitFor();
        assert.equal(new URL(page.url()).pathname,'/portal');
        await test('system-indicator').click();
        await test('status-shop').waitFor();
        assert.equal(await test('system-indicator').getAttribute('data-state'),'operational');
        assert.equal(await test('status-seo').count(),0);
        assert.ok(await test('account-security-checks').isVisible());
        assert.ok(await test('system-status').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
        await test('open-history').click();
        await test('status-history').getByText(/Recovered/).waitFor();
        assert.ok(await test('status-history').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
        console.log('Customer status, security and incident history passed',width);
        console.log('Individual portal shop, cart, business application and restricted tool access passed',width);
      }else if(shopCase==='guest'){
        await visit('/shop');
        const card=test('product-reader');
        await card.waitFor();
        await card.scrollIntoViewIfNeeded();
        await page.evaluate(()=>document.fonts.ready);
        const box=await card.boundingBox();
        assert.ok(box.height<600&&box.x>=0&&box.x+box.width<=width+1,JSON.stringify(box));
        assert.ok(await card.evaluate(node=>node.scrollWidth<=node.clientWidth+1));
        for(const id of ['compare-toggle-reader','favorite-toggle-reader','product-share-reader','add-to-cart-reader','product-title-reader','product-image-reader'])
          assert.ok(await test(id).isVisible(),id);
        assert.match(await card.innerText(),/RQ-1234/);
        assert.match(await card.innerText(),/Workshop diagnostic/);
        await test('add-to-cart-reader').click();
        await visit('/cart');
        await test('cart-auth-required').waitFor();
        assert.equal(await test('cart-checkout').count(),0);
        assert.equal(await test('cart-signin').getAttribute('href'),'/login?next=cart');
        assert.equal(await test('cart-register').getAttribute('href'),'/register?next=cart');
        assert.ok(requests.every(([path])=>path==='/shop/quote'));
        console.log('Compact shop',width,Math.round(box.height),'px and guest gate passed');
      }else{
        await visit('/cart');
        await test('cart-account').waitFor();
        assert.equal(await test('cart-account').inputValue(),'');
        assert.equal(await test('cart-checkout').count(),0);
        await Promise.all([page.waitForResponse(r=>r.url().endsWith('/payments/shipping-quote')),
          test('cart-account').selectOption('b')]);
        await test('cart-checkout').waitFor();
        assert.ok(requests.some(([p,c])=>p==='/payments/quote'&&c==='b'));
        assert.ok(requests.some(([p,c])=>p==='/payments/shipping-quote'&&c==='b'));
        assert.ok(requests.every(([path,id])=>path==='/shop/quote'||id==='b'));
        await test('cart-delivery-method').selectOption('one');
        assert.ok(await test('cart-checkout').isEnabled());
        await Promise.all([page.waitForResponse(r=>r.url().endsWith('/payments/shipping-quote')&&r.request().postDataJSON().customer_id==='a'),
          test('cart-account').selectOption('a')]);
        await test('cart-delivery-method').waitFor();
        assert.equal(await test('cart-delivery-method').inputValue(),'');
        assert.ok(await test('cart-checkout').isDisabled());
        console.log('Selected purchasing account used for pricing and shipping, delivery reset after switch');
        await visit('/portal/wallet');
        await test('wallet-selector').selectOption('a');
        await test('ledger-entry-one').waitFor();
        assert.equal(await test('request-funding').count(),0);
        await page.getByLabel('Search ledger').fill('other');
        assert.equal(await test('ledger-entry-one').count(),0);
        await test('wallet-selector').selectOption('b');
        await test('request-funding').waitFor();
        assert.match(await test('wallet-available').innerText(),/25/);
        assert.equal(await test('funding-two').locator('td').nth(2).innerText(),'—');
        await visit('/portal/shop/orders');
        await test('shop-customer-order-test').waitFor();
        await page.getByLabel('Search orders').fill('missing');
        assert.equal(await test('shop-customer-order-test').count(),0);
        await page.getByLabel('Search orders').fill('RQ-1234');
        await test('shop-customer-order-test').waitFor();
        await visit('/portal');
        await test('portal-product-reader').waitFor();
        const picks=await test('portal-recommendations').boundingBox();
        const stats=await page.locator('.rq-overview-pair>.stats-grid>*').evaluateAll(nodes=>
          nodes.map(n=>{const r=n.getBoundingClientRect();return [r.x,r.y]}));
        assert.equal(stats.length,4);
        assert.ok(picks.x+picks.width<=stats[0][0]+1 && stats[0][0]<stats[1][0] &&
          stats[0][0]===stats[2][0] && stats[2][1]>stats[0][1],JSON.stringify({picks,stats}));
        console.log('Compact recommendations, account totals, wallet, ledger and order filters passed');
      }
      assert.deepEqual(faults,[]);assert.deepEqual(writes,[]);
      return;
    }
    if(launch){
      const start=Date.now();
      await visit(launch==='ios'?'/':'/app');
      await test('rteq-launch').waitFor();
      assert.equal(await page.title(),'RteQ');
      assert.equal(await page.locator('link[rel="manifest"]').getAttribute('href'),'/manifest.json');
      assert.equal(await test('auth-title').count(),0);
      if(launch==='guest'){
        await test('auth-title').waitFor();
        assert.equal(new URL(page.url()).pathname,'/login');
        assert.equal(await test('auth-back-site').count(),0);
      }else{
        const home=staff?'/workspace':'/portal';
        await test('dashboard-greeting').waitFor();
        if(staff&&!account){
          await test('quality-run').click();
          await page.getByText('67% (2/3)',{exact:false}).first().waitFor();
          await page.locator('.quality-report article summary').first().click();
          assert.equal(await page.locator('.quality-report a[href*="sample-chat"]').getAttribute('href'),
            '/workspace/messages?tab=live&chat=sample-chat');
        }else assert.equal(await test('quality-run').count(),0);
        assert.equal(new URL(page.url()).pathname,home);
        assert.equal(await test('workspace-view-website').count(),0);
        assert.equal(await test('install-rteq').count(),0);
        const canRequest=!staff && (!account || account.permissions.some(p=>['self.write','dealer.read'].includes(p)));
        assert.equal(await test('dashboard-request-support').count(),0);
        assert.equal(await test('dashboard-assistant').count(),0);
        if(!staff){
          assert.equal(await test('sidebar-profile').getAttribute('href'),'/portal/profile');
          assert.equal(await test('workspace-nav-profile').count(),0);
          assert.equal(await test('workspace-nav-customer_assistant').count(),0);
          assert.equal(await test('workspace-nav-shop_favorites').count(),0);
          assert.equal(await test('workspace-nav-shop_orders').count(),0);
          assert.equal(await test('portal-chat-open').innerText(),'RTEQ Assistant');
          assert.equal(await test('portal-shop-link').getAttribute('href'),'/portal/shop');
          assert.equal(await test('workspace-nav-support').getAttribute('href'),'/portal/support');
        }
        const accountMenuButton=staff?test('workspace-mobile-menu'):test('portal-web-mobile-menu');
        await accountMenuButton.click();
        await test('brand-home-link').click();
        assert.equal(await accountMenuButton.getAttribute('aria-expanded'),'false');
        assert.equal(new URL(page.url()).pathname,home);
        if(!staff){
          await accountMenuButton.click();
          await test('workspace-nav-support').click();
          await test('support-overview').waitFor();
          assert.equal(await test('new-ticket-button').count(),canRequest?1:0);
        }
        if(canRequest){
          await test('new-ticket-button').click();
          await test('ticket-tool').waitFor();
          assert.equal(new URL(page.url()).pathname,'/portal/support/new');
          assert.equal(await test('ticket-subject').count(),0);
          await test('ticket-tool').selectOption('expired');
          await page.getByText(/has expired/).first().waitFor();
          assert.equal(await test('ticket-subject').count(),0);
        }
      }
      assert.equal(await test('rteq-launch').count(),0);
      assert.ok(Date.now()-start>=2000);
      console.log(width,launch,account?.roles[0] || (staff?'staff':'customer/guest'),'installed launch passed');
    }else if(staff) {
      await visit('/workspace/files/vehicles');
      assert.equal(await test('brand-home-link').getAttribute('href'),'/workspace');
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
      await visit('/workspace/status');
      await test('status-seo').waitFor();
      assert.equal(await test('system-indicator').getAttribute('data-state'),'warning');
      await page.evaluate(()=>window.dispatchEvent(new Event('offline')));
      await page.locator('[data-testid=system-indicator][data-state=unavailable]').waitFor();
      assert.equal(await test('status-seo').count(),0);
      console.log(width,'staff status warning and offline states passed');
      console.log(width,'staff catalogue, parent, category and import dialog passed');
    } else {
      await visit('/portal/support');
      assert.equal(await test('brand-home-link').getAttribute('href'),'/portal');
      if(width===390){
        await test('portal-web-mobile-menu').click();
        await page.evaluate(()=>{
          const event=new Event('beforeinstallprompt',{cancelable:true});
          event.prompt=async()=>{document.body.dataset.installPrompt='shown';};
          window.dispatchEvent(event);
        });
        await test('install-rteq').click();
        assert.equal(await page.locator('body').getAttribute('data-install-prompt'),'shown');
        await test('portal-web-mobile-menu').click();
      }
      const reminder=test('cart-recovery');
      assert.equal(await reminder.getByRole('link').getAttribute('href'),'/cart');
      await reminder.getByRole('button',{name:'Later'}).click();
      assert.equal(await reminder.count(),0);
      await test('ticket-status-filter').selectOption('closed');
      await page.getByText('No requests match these filters.').waitFor();
      await test('reset-ticket-filters').click();
      await test('open-ticket-existing').waitFor();
      const queueSearch=page.locator('.support-ticket-filters input');
      await queueSearch.fill('unmatched');
      await page.getByText('No requests match these filters.').waitFor();
      await queueSearch.fill('workshop CONNECTION');
      await test('open-ticket-existing').waitFor();
      await test('new-ticket-button').click();
      const tool=test('ticket-tool'), subject=test('ticket-subject');
      for(const [state,message] of [['missing',/do not have a support licence/],['expired',/has expired/]]){
        await tool.selectOption(state);
        await page.getByText(message).first().waitFor();
        assert.equal(await subject.count(),0);
      }
      const filter=test('ticket-device-search');
      await filter.fill('example 8472');
      assert.match(await test('device-match-count').innerText(),/Matches · 1 \/ 3/);
      assert.equal(await tool.inputValue(),'expired');
      assert.deepEqual(await tool.evaluate(select=>Array.from(select.options,option=>option.value)),['','expired','active']);
      await tool.selectOption('active');
      assert.equal(await filter.inputValue(),'');
      await subject.fill('Synthetic request');
      const related=test('device-open-requests');
      assert.equal(await related.getByRole('link').getAttribute('href'),'/portal/support/existing');
      await filter.fill('unmatched');
      assert.match(await test('device-match-count').innerText(),/No devices match/);
      assert.equal(await tool.inputValue(),'active');
      assert.equal(await subject.inputValue(),'Synthetic request');
      await filter.fill('SKU-expired');
      await tool.selectOption('expired');
      await page.getByText(/has expired/).first().waitFor();
      assert.equal(await related.count(),0);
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
      await test('account-history').click();
      await page.getByText('Reader manual.pdf',{exact:false}).first().waitFor();
      assert.equal(await page.locator('.account-activity a').getAttribute('href'),'/portal/shop/orders?order_id=purchase');
      await test('register-device').click();
      assert.equal(await test('account-history').getAttribute('aria-expanded'),'false');
      assert.equal(await test('register-device').getAttribute('aria-expanded'),'true');
      assert.ok(await page.locator('.account-activity').evaluate(section=>section.scrollWidth<=section.clientWidth+1));
      await page.getByLabel('Serial number',{exact:true}).fill('DEVICE-1234');
      assert.match(await test('renewal-estimate').innerText(),/125/);
      await test('device-account').selectOption('second');
      await test('portal-asset-tab-updates').waitFor();
      assert.equal(await test('register-device').count(),0);
      assert.equal(await page.getByText('Reader manual.pdf',{exact:false}).count(),0);
      await test('renewals').getByText('No renewals in this period.').waitFor();
      for(const id of ['portal-asset-tab-tools','account-support','device-support-expired','device-matches']){
        assert.equal(await test(id).count(),0);
      }
      assert.equal(await test('renewals').getByRole('link').count(),0);
      await test('device-account').selectOption('shop');
      await test('device-support-expired').waitFor();
      await test('renewals').getByRole('link',{name:/Request renewal/}).click();
      await subject.waitFor();
      assert.equal(await test('ticket-category').inputValue(),'sales');
      assert.match(await subject.inputValue(),/Workshop cover/);
      assert.match(await test('ticket-description').inputValue(),/Tool active/);
      assert.match(await test('ticket-description').inputValue(),/125.00 EUR/);
      console.log(width,'Account activity, download, registration and renewal estimate passed');
      await page.getByRole('link',{name:/← My devices and licences/}).click();
      await test('device-account').waitFor();
      assert.equal(await test('device-account').inputValue(),'shop');
      await visit('/portal/devices');
      await test('device-support-expired').click();
      await test('device-licence-enquiry').waitFor();
      assert.equal(await tool.inputValue(),'expired');
      assert.equal(await subject.count(),0);
      await test('device-licence-enquiry').click();
      assert.equal(await test('ticket-category').inputValue(),'sales');
      assert.match(await subject.inputValue(),/Tool expired/);
      console.log(width,'Registered device to expired coverage and unsent quote passed');
      await visit('/portal/remote');
      await test('remote-consent-review').click();
      assert.match(await test('remote-consent-context').innerText(),/RT-EXAMPLE.*Workshop PC.*Check connection.*Attended/);
      assert.ok(await test('remote-consent-confirm').isDisabled());
      await test('remote-consent-cancel').click();
      await test('new-remote-request').click();
      await test('remote-ticket').selectOption('existing');
      await test('remote-device').selectOption('pc');
      assert.equal(await test('remote-device').locator('option[value=other]').count(),0);
      await visit('/portal/files');
      const circuit=test('circuit-files');
      await circuit.waitFor();
      assert.ok(await circuit.evaluate(svg=>{
        const bounds=svg.getBoundingClientRect(),box=svg.parentElement.getBoundingClientRect();
        return bounds.width>150 && bounds.left>=box.left && bounds.right<=box.right && bounds.right<=window.innerWidth;
      }));
      await page.emulateMedia({reducedMotion:'reduce'});
      assert.equal(await circuit.locator('.service-trace').evaluate(path=>getComputedStyle(path).animationName),'none');
      console.log(width,'remote consent, endpoint matching and file illustration passed');
      console.log(width,'support coverage changes, read-only garage, vehicle context and renewal passed');
    }
    if(!launch){
      await visit(staff?'/workspace/messages?tab=live&chat=sample-chat':'/portal/assistant');
      const area=test(staff?'website-chat-inbox':'chat-panel');
      await area.getByText('Latest reply',{exact:true}).waitFor();
      if(staff)await test('chat-ownership').waitFor();
      else {
        assert.equal(await test('request-live-agent').count(),0);
        await test('portal-chat-guide').click();
        assert.equal(await area.locator('.portal-chat-help a').count(),3);
        await test('portal-chat-guide').click();
        assert.equal(await area.locator('.portal-chat-byline time').last().getAttribute('datetime'),'2026-03-01T10:00:00Z');
        assert.ok(await area.evaluate(panel=>panel.scrollWidth<=panel.clientWidth+1));
      }
      await area.getByTestId('earlier-chat-turns').click();
      await area.getByText('Earlier question',{exact:true}).waitFor();
      assert.equal(await area.getByText('Latest reply',{exact:true}).count(),1);
      if(!staff){
        await area.getByRole('button',{name:'Jump to latest'}).click();
        assert.ok(await area.locator('.rteq-chat-body').evaluate(body=>body.scrollHeight-body.scrollTop-body.clientHeight<2));
      }
      console.log(width,staff?'staff':'customer','chat history and latest reply passed');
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
  const manifest=JSON.parse(fs.readFileSync(path.join(build,'manifest.json')));
  assert.deepEqual([manifest.name,manifest.short_name,manifest.start_url,manifest.display],['RteQ','RteQ','/app','standalone']);
  for(const item of [...manifest.icons,{src:'/brand/rteq-180.png',sizes:'180x180'}]){
    const png=fs.readFileSync(path.join(build,item.src));
    assert.equal(png.toString('hex',0,8),'89504e470d0a1a0a');
    assert.equal(png.readUInt32BE(16)+'x'+png.readUInt32BE(20),item.sizes);
    assert.ok(png.length>900);
  }
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    await workerSmoke(browser,manifest);
    for(const width of [1280,390])await smoke(browser,width,false,'',null,'guest');
    await smoke(browser,1280,false,'',null,'member');
    await smoke(browser,390,false,'',null,'individual');
    await smoke(browser,390,true,'app');
    await smoke(browser,390,false,'ios');
    await smoke(browser,390,false,'guest');
    // Synthetic sessions exercise launch routing and the logo, not server authorization.
    const roles={
      admin:'customer.read', finance:'finance.read', technician:'support.read',
      finance_manager:'finance.write', tuning_manager:'tuning.catalog.read',
      customer_support:'support.read', catalogue_manager:'catalog.write',
      auditor:'audit.read', accountant_read_only:'finance.read', marketing:'marketing.write',
      sales_manager:'sales.view', sales_rep:'sales.view', custom_workshop_lead:'support.read',
    };
    for(const [role,permission] of Object.entries(roles)){
      await smoke(browser,390,true,'app',{...admin,roles:[role],permissions:[permission]});
    }
    await smoke(browser,390,false,'app',{...customer,roles:['dealer'],permissions:['dealer.read']});
    await smoke(browser,390,false,'app',{...customer,permissions:['self.read']});
    for(const width of [1440,390])for(const staff of [false,true])await smoke(browser,width,staff);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
