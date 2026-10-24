import {api} from './api';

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
