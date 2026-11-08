import {API,api,onSessionInvalidated,setCsrf,publicApi} from './api';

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
