import {publicApi} from './api';

test('public measurement requests omit cookies and referrer headers',async()=>{
 const originalFetch=global.fetch;
 const fetchMock=jest.fn().mockResolvedValue({ok:true,json:async()=>({started:true})});
 global.fetch=fetchMock;
 try{
  await publicApi('/public/campaign-sessions/start','POST',{consent:true});
  expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/public/campaign-sessions/start'),expect.objectContaining({credentials:'omit',referrerPolicy:'no-referrer'}));
 }finally{global.fetch=originalFetch;}
});
