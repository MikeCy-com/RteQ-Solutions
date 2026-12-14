// Exercise the real production bundle with synthetic accounts only.
// Every network request is intercepted; no production API or customer data.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright-core');
const origin = 'https://rteq.invalid';
const build = path.resolve(__dirname, '../frontend/build');
const captures = path.resolve(__dirname, '../artifacts/portal-ui');
fs.mkdirSync(captures, {recursive:true});

async function check(browser,width,{standalone=false,individual=false}={}) {
  const context = await browser.newContext({viewport:{width,height:880},serviceWorkers:'block',locale:'en-GB'});
  if(standalone)await context.addInitScript(()=>Object.defineProperty(navigator,'standalone',{value:true}));
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors=[],writes=[];
  page.on('pageerror',error=>errors.push(error.message));
  let status='operational';
  const account={id:'synthetic-member',name:'Example Automotive Workshop',email:'member@example.test',roles:['customer'],
    language:'en',customer_ids:['synthetic-customer'],permissions:['self.read','self.write'],
    account_type:individual?'individual':'business',business_approval_state:individual?'not_required':'approved'};
  const config={brand:{name:'RTEQ',accent:'#108070'},content:{en:{}},labels:{en:{}},admin_nav:[],
    portal_nav:[
      {id:'overview',label_key:'overview',path:'/portal',icon:'home',visible:true},
      {id:'shop',label_key:'shop',path:'/portal/shop',icon:'store',visible:true,permission:'self.read'},
      ...['files','invoices','support'].map(id=>({id,label_key:id,path:'/portal/'+id,icon:'file',visible:true,permission:'self.read'})),
    ]};
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(request.method()!=='GET'){
      writes.push(request.method()+' '+url.pathname);
      return route.fulfill({status:405,json:{}});
    }
    if(url.pathname.startsWith('/api/v1/')){
      const endpoint=url.pathname.slice('/api/v1'.length);
      if(endpoint==='/system-status'){
        if(status==='error')return route.fulfill({status:503,json:{detail:'Synthetic monitor failure'}});
        const level=status==='stale'?'unavailable':status;
        return route.fulfill({json:{state:level,stale:false,operations:false,
          at:new Date(Date.now()-(status==='stale'?180000:0)).toISOString(),
          services:{platform:{state:level,reason:level==='unavailable'?'offline':'ok',ms:10},shop:{state:'operational',reason:'ok',ms:20}},
          security:{email:true,mfa:false,recovery:false,session:false}}});
      }
      const responses={
        '/public/config':config,'/auth/session':{user:account},'/portal/notifications':[],
        '/auth/profile':{details:{name:account.name,country_code:'CY'}},
        '/auth/profile/options':{countries:[],timezones:[],languages:['en','el']},
        '/profile/business':{countries:['CY'],accounts:[]},
        '/public/chat/config':{enabled:false},
      };
      return route.fulfill({json:responses[endpoint]??[]});
    }
    const file=path.resolve(build,request.resourceType()==='document'?'index.html':'.'+url.pathname);
    if(!file.startsWith(build+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return route.fulfill({status:404,body:''});
    return route.fulfill({path:file});
  });
  const test=id=>page.getByTestId(id);
  const label=width+'-'+(standalone?'installed':'browser')+'-'+(individual?'individual':'business');
  try {
    await page.goto(origin+'/portal/status');
    await page.locator('[data-testid="system-indicator"][data-state="operational"]').waitFor();
    const mobile=width<=900;
    assert.equal(await test('portal-bottom-nav').count(),0);
    assert.equal(await test('portal-mobile-profile').count(),0);
    if(mobile){
      const menu=await test('portal-web-mobile-menu').boundingBox();
      assert.ok(menu.x<30&&menu.y<80&&menu.width>=44&&menu.height>=44,JSON.stringify(menu));
      assert.equal(await test('portal-web-mobile-menu').isVisible(),true);
      assert.equal(await page.locator('.mobile-menu-button').count(),0);
      assert.equal(await test('header-profile').isVisible(),false);
      await page.screenshot({path:path.join(captures,'account-'+label+'.png')});
      await test('portal-web-mobile-menu').click();
      const sidebar=page.locator('#rteq-account-menu');
      assert.equal(await sidebar.getAttribute('role'),'dialog');
      assert.equal(await sidebar.getAttribute('aria-modal'),'true');
      assert.equal(await page.evaluate(()=>document.body.style.overflow),'hidden');
      assert.equal(await page.locator('.workspace-main').getAttribute('aria-hidden'),'true');
      await page.screenshot({path:path.join(captures,'menu-'+label+'.png')});
      await test('portal-menu-close').click();
      assert.equal(await test('portal-web-mobile-menu').getAttribute('aria-expanded'),'false');
      assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
      await test('portal-web-mobile-menu').click();
      await page.keyboard.press('Escape');
      assert.equal(await test('portal-web-mobile-menu').getAttribute('aria-expanded'),'false');
      assert.equal(await page.evaluate(()=>document.activeElement?.getAttribute('data-testid')),'portal-web-mobile-menu');
      await test('portal-web-mobile-menu').click();
    } else {
      assert.equal(await test('portal-web-mobile-menu').isVisible(),false);
      await page.screenshot({path:path.join(captures,'account-'+label+'.png')});
    }
    const settings=test('portal-settings-link');
    await settings.scrollIntoViewIfNeeded();
    assert.equal(await settings.evaluate(node=>node.previousElementSibling?.getAttribute('data-testid')),'workspace-nav-invoices');
    const positions=await settings.evaluate(node=>{
      const icon=node.querySelector('svg').getBoundingClientRect(),text=node.querySelector('span').getBoundingClientRect();
      return {iconRight:icon.right,textLeft:text.left,rowLeft:node.getBoundingClientRect().left,iconLeft:icon.left};
    });
    assert.ok(positions.iconRight<positions.textLeft&&positions.iconLeft-positions.rowLeft<24,JSON.stringify(positions));
    assert.equal(await page.locator('.workspace-sidebar-bottom [data-testid="portal-settings-link"]').count(),0);
    if(mobile){
      // Escape already reopened the drawer above; it must be closed through
      // its own close control, not by clicking the obscured hamburger beneath it.
      const sidebar=page.locator('#rteq-account-menu');
      await sidebar.evaluate(node=>{node.scrollTop=node.scrollHeight;});
      await settings.scrollIntoViewIfNeeded();
    }
    const shopLink=test('portal-shop-link');
    assert.equal((await shopLink.innerText()).trim(),'My Shop');
    await page.screenshot({path:path.join(captures,'menu-settings-'+label+'.png')});
    await settings.click({force:mobile});
    await page.waitForURL('**/portal/profile?tab=personal_details');
    if(mobile){
      assert.equal(await test('portal-web-mobile-menu').getAttribute('aria-expanded'),'false');
      await page.goto(origin+'/portal/shop');
      await test('portal-web-mobile-menu').click();
      await page.waitForFunction(()=>document.querySelector('[data-testid="portal-web-mobile-menu"]')?.getAttribute('aria-expanded')==='true');
      await shopLink.waitFor({state:'visible'});
      await shopLink.scrollIntoViewIfNeeded();
      assert.equal((await shopLink.innerText()).trim(),'My Shop');
      await shopLink.click();
      await page.waitForURL('**/portal/shop');
      assert.equal(await test('portal-web-mobile-menu').getAttribute('aria-expanded'),'false');
    }
    // Validate monitor failures, stale evidence, real outages and recovery.
    if(width===390&&!individual&&!standalone){
      status='error';await page.goto(origin+'/portal/status');
      await page.waitForFunction(()=>document.querySelector('[data-testid="system-indicator"]')?.title.includes('Status not verified'));
      assert.equal(await test('system-indicator').getAttribute('data-state'),'warning');
      for(const [sample,expected] of [['unavailable','unavailable'],['stale','warning'],['operational','operational']]){
        status=sample;
        await page.getByRole('button',{name:'Refresh',exact:true}).click();
        await page.locator(`[data-testid="system-indicator"][data-state="${expected}"]`).waitFor();
        if(sample==='stale')assert.match(await test('status-summary').innerText(),/fresh reading/);
      }
      await page.evaluate(()=>window.dispatchEvent(new Event('offline')));
      await page.locator('[data-testid="system-indicator"][data-state="unavailable"]').waitFor();
      assert.match(await test('system-indicator').getAttribute('title'),/Device offline/);
      await page.evaluate(()=>window.dispatchEvent(new Event('online')));
      await page.locator('[data-testid="system-indicator"][data-state="operational"]').waitFor();
    }
    assert.ok(await page.locator('.workspace-header').evaluate(node=>node.scrollWidth<=node.clientWidth+1));
    assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
    console.log('Customer web/mobile navigation and status UI passed',label);
  } catch(error) {
    await page.screenshot({path:path.join(captures,'failure-'+label+'.png')});
    console.error('Synthetic UI failure',label,page.url(),errors,writes);
    throw error;
  } finally {await context.close();}
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    for(const width of [320,390,768,1280])await check(browser,width);
    await check(browser,390,{standalone:true});
    await check(browser,390,{individual:true});
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
