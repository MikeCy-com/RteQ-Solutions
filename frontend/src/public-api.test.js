import {publicApi} from './api';
import {campaignSessionStartPayload} from './campaign-tracking';

test('campaign sessions use the expanded consent version',()=>{
 const payload=campaignSessionStartPayload('5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a','/products/phoenix','?utm_source=copy_link&utm_medium=social&utm_campaign=product_share');
 expect(payload.consent_version).toBe('v2');
 expect(payload.consent).toBe(true);
 expect(payload.utm_source).toBe('copy_link');
});

test('partner referral codes are included only when they match the public token format',()=>{
 const code='0123456789abcdef0123456789abcdef';
 expect(campaignSessionStartPayload('5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a','/','?rteq_ref='+code).partner_referral_code).toBe(code);
 expect(campaignSessionStartPayload('5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a','/','?rteq_ref=person@example.com').partner_referral_code).toBeUndefined();
});

test('public measurement requests omit cookies and referrer headers',async()=>{
 const originalFetch=global.fetch;
 const fetchMock=jest.fn().mockResolvedValue({ok:true,json:async()=>({started:true})});
 global.fetch=fetchMock;
 try{
  await publicApi('/public/campaign-sessions/start','POST',{consent:true});
  expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/public/campaign-sessions/start'),expect.objectContaining({credentials:'omit',referrerPolicy:'no-referrer'}));
 }finally{global.fetch=originalFetch;}
});
