jest.mock('./api',()=>({publicApi:jest.fn()}));

import {publicApi} from './api';
import {CAMPAIGN_CONSENT_KEY,CAMPAIGN_SESSION_KEY,LEGACY_CAMPAIGN_SESSION_KEY,campaignCheckoutAttribution,campaignEventPayload,campaignReferralPayload,clearLegacyCampaignSession,readCampaignConsent,recordCampaignEvent,registerCampaignSessionStart,saveCampaignConsent,saveCampaignSession} from './campaign-tracking';

beforeEach(()=>{
 localStorage.clear();sessionStorage.clear();jest.clearAllMocks();
});

test('older page-only consent does not silently authorize expanded attribution',()=>{
 localStorage.setItem('rteq-campaign-measurement-v1','allowed');
 expect(readCampaignConsent()).toBe('unset');
 expect(CAMPAIGN_CONSENT_KEY).toBe('rteq-campaign-measurement-v2');
 expect(CAMPAIGN_SESSION_KEY).toBe('rteq-campaign-session-v2');
 sessionStorage.setItem(LEGACY_CAMPAIGN_SESSION_KEY,'legacy-session-id');
 expect(clearLegacyCampaignSession()).toBe('legacy-session-id');
 expect(sessionStorage.getItem(LEGACY_CAMPAIGN_SESSION_KEY)).toBeNull();
});

test('checkout carries only the active opt-in session and event payload is scoped to a public path',()=>{
 saveCampaignConsent('allowed');
 const sessionId='5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a';
 saveCampaignSession(sessionId);
 expect(campaignCheckoutAttribution()).toEqual({campaign_session_id:sessionId,campaign_consent:true,campaign_consent_version:'v2'});
 expect(campaignEventPayload(sessionId,'add_to_cart','/products/phoenix?private=value')).toEqual({session_id:sessionId,consent:true,consent_version:'v2',event:'add_to_cart',path:'/products/phoenix'});
});

test('partner referral attribution payload requires opt-in and validates the opaque code',()=>{
 const sessionId='5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a';
 const code='0123456789abcdef0123456789abcdef';
 expect(campaignReferralPayload(sessionId,`?rteq_ref=${code}`)).toBeNull();
 saveCampaignConsent('allowed');
 expect(campaignReferralPayload(sessionId,`?rteq_ref=${code}`)).toEqual({session_id:sessionId,consent:true,consent_version:'v2',partner_referral_code:code});
 expect(campaignReferralPayload(sessionId,'?rteq_ref=customer@example.com')).toBeNull();
});

test('event tracking sends nothing until the visitor opts in',async()=>{
 await expect(recordCampaignEvent('add_to_cart')).resolves.toBe(false);
 expect(campaignCheckoutAttribution()).toEqual({});
 expect(publicApi).not.toHaveBeenCalled();
});

test('event tracking waits for the consented session start before sending events',async()=>{
 saveCampaignConsent('allowed');
 const sessionId='5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a';
 saveCampaignSession(sessionId);
 let start;
 registerCampaignSessionStart(sessionId,new Promise(resolve=>{start=resolve;}));
 publicApi.mockResolvedValue({recorded:true});
 const event=recordCampaignEvent('add_to_cart','/products/phoenix');
 expect(publicApi).not.toHaveBeenCalled();
 start(true);
 await expect(event).resolves.toBe(true);
 expect(publicApi).toHaveBeenCalledTimes(1);
});

test('opted-in event tracking uses the public request boundary',async()=>{
 saveCampaignConsent('allowed');
 saveCampaignSession('5ed9c9da-fbfc-4e1d-8e65-daf54c2c295a');
 publicApi.mockResolvedValue({recorded:true});
 await expect(recordCampaignEvent('add_to_cart','/products/phoenix')).resolves.toBe(true);
 expect(publicApi).toHaveBeenCalledWith('/public/campaign-sessions/event','POST',expect.objectContaining({consent:true,consent_version:'v2',event:'add_to_cart',path:'/products/phoenix'}));
});
