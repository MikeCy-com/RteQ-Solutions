import {publicApi} from './api';

export const CAMPAIGN_CONSENT_KEY='rteq-campaign-measurement-v2';
export const CAMPAIGN_SESSION_KEY='rteq-campaign-session-v2';
export const CAMPAIGN_CONSENT_VERSION='v2';
export const LEGACY_CAMPAIGN_SESSION_KEY='rteq-campaign-session-v1';
const pendingCampaignStarts=new Map();
const UTM_FIELDS=['utm_source','utm_medium','utm_campaign','utm_content'];
const UTM_PATTERNS={
 utm_source:/^(copy_link|facebook|instagram|linkedin|whatsapp|email|tiktok|native_share|google|bing|youtube|newsletter|partner)$/,
 utm_medium:/^(social|email|referral|organic|cpc)$/,
 utm_campaign:/^(product_share|social_post_[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$/i,
 utm_content:/^[A-Za-z0-9][A-Za-z0-9-]{0,99}$/,
};

function browserStorage(name){
 try{return typeof window==='undefined'?null:window[name];}catch{return null;}
}

export function readCampaignConsent(storage=browserStorage('localStorage')){
 try{const value=storage?.getItem(CAMPAIGN_CONSENT_KEY);return value==='allowed'||value==='declined'?value:'unset';}catch{return 'unset';}
}

export function saveCampaignConsent(value,storage=browserStorage('localStorage')){
 if(!['allowed','declined'].includes(value))throw new Error('Choose whether campaign measurement is allowed.');
 try{storage?.setItem(CAMPAIGN_CONSENT_KEY,value);return !!storage;}catch{return false;}
}

export function readCampaignSession(storage=browserStorage('sessionStorage')){
 try{return storage?.getItem(CAMPAIGN_SESSION_KEY)||'';}catch{return '';}
}

export function saveCampaignSession(sessionId,storage=browserStorage('sessionStorage')){
 try{storage?.setItem(CAMPAIGN_SESSION_KEY,sessionId);return !!storage;}catch{return false;}
}

export function clearCampaignSession(storage=browserStorage('sessionStorage')){
 try{const value=storage?.getItem(CAMPAIGN_SESSION_KEY)||'';storage?.removeItem(CAMPAIGN_SESSION_KEY);return value;}catch{return '';}
}

export function clearLegacyCampaignSession(storage=browserStorage('sessionStorage')){
 try{const value=storage?.getItem(LEGACY_CAMPAIGN_SESSION_KEY)||'';storage?.removeItem(LEGACY_CAMPAIGN_SESSION_KEY);return value;}catch{return '';}
}

export function newCampaignSessionId(cryptoApi=globalThis.crypto){
 if(typeof cryptoApi?.randomUUID==='function')return cryptoApi.randomUUID();
 if(typeof cryptoApi?.getRandomValues!=='function')throw new Error('Secure session identifiers are unavailable.');
 const bytes=cryptoApi.getRandomValues(new Uint8Array(16));
 bytes[6]=(bytes[6]&0x0f)|0x40;bytes[8]=(bytes[8]&0x3f)|0x80;
 return [...bytes].map((value,index)=>`${[4,6,8,10].includes(index)?'-':''}${value.toString(16).padStart(2,'0')}`).join('');
}

function publicPath(path){
 if(typeof path!=='string'||!path.startsWith('/')||path.startsWith('//'))return '/';
 return path.split(/[?#]/,1)[0].slice(0,300)||'/';
}

export function campaignSessionStartPayload(sessionId,path,search=''){
 const params=new URLSearchParams(search);
 const payload={session_id:sessionId,consent:true,consent_version:CAMPAIGN_CONSENT_VERSION,path:publicPath(path)};
 UTM_FIELDS.forEach((key)=>{
  const value=(params.get(key)||'').trim().toLowerCase();
  if(value&&value.length<=120&&UTM_PATTERNS[key].test(value))payload[key]=value;
 });
 const referralCode=(params.get('rteq_ref')||'').trim().toLowerCase();
 if(/^[0-9a-f]{32}$/.test(referralCode))payload.partner_referral_code=referralCode;
 return payload;
}

export function campaignSessionVisitPayload(sessionId,path){
 return {session_id:sessionId,path:publicPath(path)};
}

export function campaignReferralPayload(sessionId,search=''){
 if(readCampaignConsent()!=='allowed')return null;
 const referralCode=(new URLSearchParams(search).get('rteq_ref')||'').trim().toLowerCase();
 return /^[0-9a-f]{32}$/.test(referralCode)?{session_id:sessionId,consent:true,consent_version:CAMPAIGN_CONSENT_VERSION,partner_referral_code:referralCode}:null;
}

export function campaignEventPayload(sessionId,event,path){
 return {session_id:sessionId,consent:true,consent_version:CAMPAIGN_CONSENT_VERSION,event,path:publicPath(path)};
}

export function campaignCheckoutAttribution(){
 if(readCampaignConsent()!=='allowed')return {};
 const sessionId=readCampaignSession();
 return sessionId?{campaign_session_id:sessionId,campaign_consent:true,campaign_consent_version:CAMPAIGN_CONSENT_VERSION}:{};
}

export function registerCampaignSessionStart(sessionId,promise){
 pendingCampaignStarts.set(sessionId,promise);
 const clear=()=>{if(pendingCampaignStarts.get(sessionId)===promise)pendingCampaignStarts.delete(sessionId);};
 promise.then(clear,clear);
}

export function recordCampaignEvent(event,path=typeof window==='undefined'?'/':window.location.pathname){
 if(readCampaignConsent()!=='allowed')return Promise.resolve(false);
 const sessionId=readCampaignSession();
 if(!sessionId)return Promise.resolve(false);
 const send=()=>publicApi('/public/campaign-sessions/event','POST',campaignEventPayload(sessionId,event,path))
  .then(result=>!!result.recorded).catch(()=>false);
 const pending=pendingCampaignStarts.get(sessionId);
 return pending?pending.then(started=>started?send():false).catch(()=>false):send();
}
