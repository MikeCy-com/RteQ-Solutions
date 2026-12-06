import {API,api,onSessionInvalidated,setCsrf,publicApi,uploadFile} from './api';

test.each(['AUTH_REQUIRED','SESSION_EXPIRED','SESSION_REVOKED'])('invalidates the workspace when the API reports %s',async code=>{
 const originalFetch=global.fetch,invalidated=jest.fn(),unsubscribe=onSessionInvalidated(invalidated);
 global.fetch=jest.fn().mockResolvedValueOnce({ok:false,status:401,json:async()=>({error:{code,message:'Sign in again'}})})
  .mockResolvedValueOnce({ok:true,status:200,json:async()=>({ok:true})});
 try{
  setCsrf('old-proof');
  await expect(api('/customers')).rejects.toMatchObject({status:401,code});
  expect(invalidated).toHaveBeenCalledTimes(1);
  await api('/public/config');
  expect(global.fetch.mock.calls[1][1].headers['X-CSRF-Token']).toBe('');
 }finally{unsubscribe();global.fetch=originalFetch;}
});

test('permission denials and public account-action errors do not sign out the workspace',async()=>{
 const originalFetch=global.fetch,invalidated=jest.fn(),unsubscribe=onSessionInvalidated(invalidated);
 global.fetch=jest.fn().mockResolvedValueOnce({ok:false,status:403,json:async()=>({error:{code:'FORBIDDEN'}})})
  .mockResolvedValueOnce({ok:false,status:401,json:async()=>({error:{code:'AUTH_REQUIRED'}})});
 try{
  await expect(api('/restricted')).rejects.toMatchObject({status:403});
  await expect(publicApi('/auth/password-reset/complete','POST',{})).rejects.toMatchObject({status:401});
  expect(invalidated).not.toHaveBeenCalled();
 }finally{unsubscribe();global.fetch=originalFetch;}
});

test('profile API reports malformed server responses with endpoint context',async()=>{
 const originalFetch=global.fetch;
 global.fetch=jest.fn().mockResolvedValue({ok:true,status:200,json:async()=>{throw new SyntaxError('Unexpected non-whitespace character after JSON at position 4');}});
 try{
  await expect(api('/auth/profile')).rejects.toMatchObject({
   code:'INVALID_RESPONSE',
   status:200,
   message:'The server returned an invalid response for /auth/profile (HTTP 200). Please refresh and try again.'
  });
 }finally{global.fetch=originalFetch;}
});

test('www and apex both use the same-origin API for browser sessions',async()=>{
 const previous=global.fetch;
 global.fetch=jest.fn().mockResolvedValue({ok:true,status:200,json:async()=>({status:'ok'})});
 try {
  expect(API).toBe('/api/v1');
  await api('/auth/session');
  await publicApi('/public/config');
  expect(global.fetch).toHaveBeenNthCalledWith(1,'/api/v1/auth/session',expect.objectContaining({credentials:'include'}));
  expect(global.fetch).toHaveBeenNthCalledWith(2,'/api/v1/public/config',expect.objectContaining({credentials:'omit'}));
 }finally{global.fetch=previous;}
});


describe('image upload progress and failure handling',()=>{
 let OriginalXHR;
 let active;
 beforeEach(()=>{
  OriginalXHR=global.XMLHttpRequest;
  class FakeXHR {
   constructor(){this.upload={onprogress:null};this.headers={};active=this;}
   open(method,url){this.method=method;this.url=url;}
   setRequestHeader(key,value){this.headers[key]=value;}
   send(body){this.body=body;}
   abort(){this.onabort?.();}
  }
  global.XMLHttpRequest=FakeXHR;
 });
 afterEach(()=>{global.XMLHttpRequest=OriginalXHR;active=null;});

 test('reports bytes sent and only shows 100 after the server accepts the file',async()=>{
  const onProgress=jest.fn();
  setCsrf('csrf-test');
  const task=uploadFile('/shop/media',new File(['file content'],'product.png',{type:'image/png'}),
   undefined,{}, {onProgress});
  expect(active.method).toBe('POST');
  expect(active.url).toBe('/api/v1/shop/media');
  expect(active.withCredentials).toBe(true);
  expect(active.headers['X-CSRF-Token']).toBe('csrf-test');
  expect(active.body.get('file').name).toBe('product.png');
  active.upload.onprogress({lengthComputable:true,loaded:5,total:10});
  active.upload.onprogress({lengthComputable:true,loaded:10,total:10});
  expect(onProgress.mock.calls.map(x=>x[0])).toEqual([50,99]);
  active.status=200;
  active.responseText=JSON.stringify({url:'/api/v1/media/image-1'});
  active.onload();
  await expect(task).resolves.toEqual({url:'/api/v1/media/image-1'});
  expect(onProgress.mock.calls.map(x=>x[0])).toEqual([50,99,100]);
 });

 test('explains proxy size failures even when server replies with HTML',async()=>{
  const task=uploadFile('/cms/media',new File(['sample'],'large.png'),undefined,{}, {onProgress:jest.fn()});
  active.status=413;active.responseText='<html>Request too large</html>';
  active.onload();
  await expect(task).rejects.toMatchObject({code:'UPLOAD_TOO_LARGE',status:413});
 });

 test('allows cancelling an upload without marking it as a network outage',async()=>{
  const controller=new AbortController();
  const task=uploadFile('/cms/media',new File(['sample'],'image.png'),undefined,{},
   {onProgress:jest.fn(),signal:controller.signal});
  controller.abort();
  await expect(task).rejects.toMatchObject({code:'UPLOAD_CANCELLED'});
 });

 test('preserves authenticated session invalidation on an XHR 401',async()=>{
  const handler=jest.fn();
  const unsubscribe=onSessionInvalidated(handler);
  try{
   const task=uploadFile('/shop/media',new File(['sample'],'image.png'),undefined,{}, {onProgress:jest.fn()});
   active.status=401;
   active.responseText=JSON.stringify({error:{code:'SESSION_EXPIRED',message:'Sign in again'}});
   active.onload();
   await expect(task).rejects.toMatchObject({code:'SESSION_EXPIRED',status:401});
   expect(handler).toHaveBeenCalledTimes(1);
  }finally{unsubscribe();}
 });
});
