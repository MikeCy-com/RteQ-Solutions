import {campaignSessionStartPayload,campaignSessionVisitPayload,clearCampaignSession,newCampaignSessionId,readCampaignConsent,readCampaignSession,saveCampaignConsent,saveCampaignSession} from './campaign-tracking';

const memoryStorage=()=>{
 const values=new Map();
 return {getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,String(value)),removeItem:key=>values.delete(key)};
};

test('campaign measurement remains off unless the visitor explicitly opts in',()=>{
 const storage=memoryStorage();
 expect(readCampaignConsent(storage)).toBe('unset');
 saveCampaignConsent('declined',storage);
 expect(readCampaignConsent(storage)).toBe('declined');
 saveCampaignConsent('allowed',storage);
 expect(readCampaignConsent(storage)).toBe('allowed');
});

test('campaign session storage is tab-scoped and can be cleared on withdrawal',()=>{
 const storage=memoryStorage();
 expect(saveCampaignSession('session-1',storage)).toBe(true);
 expect(readCampaignSession(storage)).toBe('session-1');
 expect(clearCampaignSession(storage)).toBe('session-1');
 expect(readCampaignSession(storage)).toBe('');
});

test('session start includes only allowlisted campaign tags after consent and excludes query data',()=>{
 const payload=campaignSessionStartPayload('a5a2ee8c-8bd1-4fab-bd3d-75bd8fdf6a34','/products/phoenix','?utm_source=facebook&utm_medium=social&utm_campaign=social_post_a5a2ee8c-8bd1-4fab-bd3d-75bd8fdf6a34&utm_content=phoenix&utm_term=private%20search&q=private');
 expect(payload).toEqual({session_id:'a5a2ee8c-8bd1-4fab-bd3d-75bd8fdf6a34',consent:true,consent_version:'v1',path:'/products/phoenix',utm_source:'facebook',utm_medium:'social',utm_campaign:'social_post_a5a2ee8c-8bd1-4fab-bd3d-75bd8fdf6a34',utm_content:'phoenix'});
});

test('unsafe UTM values and query strings are omitted from session records',()=>{
 const payload=campaignSessionStartPayload('session-2','/products/phoenix?email=person@example.com','?utm_source=person%40example.com&utm_campaign=alice_smith&utm_content=customer@example.com');
 expect(payload.path).toBe('/products/phoenix');
 expect(payload).not.toHaveProperty('utm_source');
 expect(payload).not.toHaveProperty('utm_campaign');
 expect(payload).not.toHaveProperty('utm_content');
 expect(campaignSessionVisitPayload('session-2','/products/phoenix?q=private')).toEqual({session_id:'session-2',path:'/products/phoenix'});
});

test('campaign session identifiers use secure UUIDs',()=>{
 const id=newCampaignSessionId({randomUUID:()=> 'a5a2ee8c-8bd1-4fab-bd3d-75bd8fdf6a34'});
 expect(id).toMatch(/^[0-9a-f-]{36}$/i);
});
