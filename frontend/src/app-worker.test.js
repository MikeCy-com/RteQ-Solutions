/** @jest-environment node */
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const origin='https://rteq.invalid';
// Jest's isolated Node environment may lack the browser Fetch globals.
class TestResponse{
 constructor(body,options){
  this.body=body;this.status=options.status;
  this.headers={get:key=>options.headers?.[key]};
 }
 async text(){return this.body;}
}
function setup(){
 const handlers={};
 const self={location:{origin},addEventListener:(type,fn)=>{handlers[type]=fn;}};
 const fetch=jest.fn();
 const worker=fs.readFileSync(path.join(__dirname,'../public/rteq-sw.js'),'utf8');
 vm.runInNewContext(worker,{self,fetch,URL,Response:TestResponse});
 return {fetch,visit:(url,method='GET',mode='navigate')=>{
  let result;
  handlers.fetch({request:{url:new URL(url,origin).href,method,mode},respondWith:promise=>{result=promise;}});
  return result;
 }};
}
test('worker leaves the site, API requests, mutations and other origins alone',()=>{
 const {fetch,visit}=setup();
 for(const url of ['/','/api/v1/auth/session','/portal-news','https://elsewhere.invalid/app'])expect(visit(url)).toBeUndefined();
 expect(visit('/app','POST')).toBeUndefined();
 expect(visit('/portal','GET','cors')).toBeUndefined();
 expect(fetch).not.toHaveBeenCalled();
});
test('fresh responses pass through and connection failures return only a generic retry',async()=>{
 const {fetch,visit}=setup();
 const signedOut=new TestResponse('Please sign in',{status:401});
 fetch.mockResolvedValueOnce(signedOut).mockRejectedValueOnce(new Error('offline'));
 expect(await visit('/login')).toBe(signedOut);
 const offline=await visit('/workspace/customers/private-record');
 expect(offline.status).toBe(503);
 expect(offline.headers.get('Cache-Control')).toBe('no-store');
 const body=await offline.text();
 expect(body).toContain('href="/app"');
 expect(body).not.toContain('private-record');
});
