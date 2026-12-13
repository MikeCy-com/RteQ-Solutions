import React,{useState,useEffect,useRef} from 'react';
import {Outlet,useLocation,useNavigate,Link} from 'react-router-dom';
import {ArrowRight,ArrowUp,Menu,X,Search,Globe2,Store,ShoppingCart,Instagram,Facebook,Youtube,Linkedin} from 'lucide-react';
import {useApp} from '../context';
import {api,publicApi} from '../api';
import {PublicLink,localizedPath} from '../public-links';
import {Icon} from './Elements';
import {StaticPageContent} from './CmsPageContent';
import WebsiteChat from './WebsiteChat';
import PublicExperience from './PublicExperience';
import './CartMotion.css';
import {visiblePublicNavigation,dedupeFooterColumns} from '../public-navigation';
import {useCart} from '../shop-context';
import {CAMPAIGN_CONSENT_KEY,campaignReferralPayload,campaignSessionStartPayload,campaignSessionVisitPayload,clearCampaignSession,clearLegacyCampaignSession,newCampaignSessionId,readCampaignConsent,readCampaignSession,registerCampaignSessionStart,saveCampaignConsent,saveCampaignSession} from '../campaign-tracking';
import '../public-v2.css';
import {websiteThemeVariables} from '../website-theme';

const staticPageForPath=(pathname:string,search:string)=>{
 const path=pathname.replace(/^\/el(?=\/|$)/,'').replace(/\/$/,'')||'/';
 if(path==='/services'){
  const category=new URLSearchParams(search).get('category');
  return category?`service-${category}`:'services';
 }
 if(path.startsWith('/services/'))return `service-${path.slice('/services/'.length)}`;
 return ({'/support':'support','/company':'company','/contact':'contact','/privacy-policy':'privacy-policy','/terms-and-conditions':'terms-and-conditions','/refund-returns':'refund-returns','/rights-reserved':'rights-reserved'} as Record<string,string>)[path]||'';
};

export default function PublicLayoutV2(){
 const{config,user,t,local,language,setLanguage,error}=useApp();const location=useLocation(),navigate=useNavigate();
 const[open,setOpen]=useState(false),[q,setQ]=useState(''),[email,setEmail]=useState(''),[consent,setConsent]=useState(false),[subscribed,setSubscribed]=useState(false);
 const[copyrightYear,setCopyrightYear]=useState(()=>new Date().getFullYear());
 const[trackingChoice,setTrackingChoice]=useState(()=>readCampaignConsent()),[privacyOpen,setPrivacyOpen]=useState(()=>readCampaignConsent()==='unset');
 const{count}=useCart();const footer=config.composition?.footer;const menu=useRef<HTMLElement>(null);
 const trackingChoiceRef=useRef(trackingChoice),lastTrackedPath=useRef(''),lastTrackedReferral=useRef(''),pendingStart=useRef<{id:string;promise:Promise<boolean>}|null>(null);
 const bare=location.pathname.replace(/^\/el(?=\/|$)/,'')||'/';
 const requiredLegalLinks=[
  {path:'/privacy-policy',label:{en:'Privacy Policy',el:'Πολιτική απορρήτου'}},
  {path:'/terms-and-conditions',label:{en:'Terms and Conditions',el:'Όροι και προϋποθέσεις'}},
  {path:'/refund-returns',label:{en:'Refund and Returns Policy',el:'Πολιτική επιστροφών'}}
 ];
 const legalFooterLinks=[...requiredLegalLinks,...(footer?.legal_links||[]).filter((link:any)=>!requiredLegalLinks.some(item=>item.path===link.path)&&link.path!=='/rights-reserved'&&typeof link.path==='string'&&link.path.startsWith('/')&&!/(privacy|terms|refund|return|rights reserved|δικαιωμάτων)/i.test(local(link.label)))];
 const publicNav=visiblePublicNavigation(config.public_nav||[]).filter((item:any)=>!['/products','/knowledge','/assistant'].includes(item.path)&&!['products','knowledge','assistant'].includes(item.id));
 if(!publicNav.some((item:any)=>item.path==='/events'))publicNav.push({id:'events',label_key:'events',path:'/events',icon:'calendar',visible:true});
 if(!publicNav.some((item:any)=>item.path==='/partner-centres'))publicNav.push({id:'partner_centres',label_key:'partner_centres',path:'/partner-centres',icon:'map_pin',visible:true});
 // Each destination is listed once across the footer: CMS columns win, the network column only adds what is missing.
 const footerColumns=dedupeFooterColumns([...(footer?.columns||[]),{title:{en:'Network & events',el:'Δίκτυο & εκδηλώσεις'},links:[{label:{en:'Partner centres',el:'Κέντρα συνεργατών'},path:'/partner-centres'},{label:{en:'Events',el:'Εκδηλώσεις'},path:'/events'},{label:{en:'Training',el:'Εκπαίδευση'},path:'/training'}]}]).map((col:any)=>({...col,links:(col.links||[]).map((link:any)=>link.path==='/products'?{...link,path:'/shop'}:link)}));
 useEffect(()=>{setOpen(false);window.scrollTo(0,0);setLanguage(location.pathname.startsWith('/el')?'el':'en');},[location.pathname,setLanguage]);
 useEffect(()=>{
  const refreshCopyrightYear=()=>{
   const currentYear=new Date().getFullYear();
   setCopyrightYear(previous=>previous===currentYear?previous:currentYear);
  };
  const interval=window.setInterval(refreshCopyrightYear,60_000);
  return()=>window.clearInterval(interval);
 },[]);
 useEffect(()=>{trackingChoiceRef.current=trackingChoice;},[trackingChoice]);
 useEffect(()=>{
  const referral=campaignReferralPayload(readCampaignSession(),location.search);
  const referralCode=referral?.partner_referral_code||'';
  const newReferral=!!referralCode&&lastTrackedReferral.current!==referralCode;
  const shouldRecordVisit=lastTrackedPath.current!==location.pathname;
  if(trackingChoice!=='allowed'||(!shouldRecordVisit&&!newReferral))return;
  lastTrackedPath.current=location.pathname;
  if(newReferral)lastTrackedReferral.current=referralCode;
  let sessionId=readCampaignSession();
  if(!sessionId){
   try{sessionId=newCampaignSessionId();if(!saveCampaignSession(sessionId))return;}catch{return;}
   const promise=publicApi('/public/campaign-sessions/start','POST',campaignSessionStartPayload(sessionId,location.pathname,location.search))
    .then(()=>true).catch(()=>{if(readCampaignSession()===sessionId)clearCampaignSession();return false;});
   registerCampaignSessionStart(sessionId,promise);
   pendingStart.current={id:sessionId,promise};
   promise.then(()=>{if(pendingStart.current?.id===sessionId)pendingStart.current=null;});
   return;
  }
  const pending=pendingStart.current;
  const recordVisit=()=>{
   if(trackingChoiceRef.current!=='allowed')return;
   if(shouldRecordVisit)publicApi('/public/campaign-sessions/visit','POST',campaignSessionVisitPayload(sessionId,location.pathname)).then(result=>{
    if(!result.recorded&&readCampaignSession()===sessionId)clearCampaignSession();
   }).catch(()=>{if(readCampaignSession()===sessionId)clearCampaignSession();});
   const referralPayload=campaignReferralPayload(sessionId,location.search);
   if(newReferral&&referralPayload)publicApi('/public/campaign-sessions/referral','POST',referralPayload).catch(()=>{});
  };
  let startPromise:Promise<boolean>|null=null;if(pending&&pending.id===sessionId)startPromise=pending.promise;
  if(startPromise)startPromise.then(started=>{if(started)recordVisit();});else recordVisit();
 },[trackingChoice,location.pathname,location.search]);
 useEffect(()=>{if(!open)return;const old=document.body.style.overflow;document.body.style.overflow='hidden';menu.current?.querySelector<HTMLElement>('a')?.focus();const close=(e:KeyboardEvent)=>{if(e.key==='Escape')setOpen(false);};window.addEventListener('keydown',close);return()=>{document.body.style.overflow=old;window.removeEventListener('keydown',close);};},[open]);
 const changeLanguage=()=>{const next=language==='en'?'el':'en';setLanguage(next);navigate(localizedPath(bare,next)+location.search);};
 const revokeCampaignSessions=(sessionIds:string[])=>sessionIds.filter(Boolean).forEach(sessionId=>{const pending=pendingStart.current;const revoke=()=>publicApi('/public/campaign-sessions/revoke','POST',{session_id:sessionId}).catch(()=>{});if(pending&&pending.id===sessionId)pending.promise.then(revoke);else revoke();});
 const chooseTracking=(choice:'allowed'|'declined')=>{
  const saved=saveCampaignConsent(choice);
  if(choice==='allowed'&&!saved){trackingChoiceRef.current='unset';setTrackingChoice('unset');setPrivacyOpen(false);return;}
  setTrackingChoice(choice);trackingChoiceRef.current=choice;setPrivacyOpen(false);
  const legacySessionId=clearLegacyCampaignSession();
  if(choice==='declined'){
   lastTrackedPath.current='';lastTrackedReferral.current='';revokeCampaignSessions([clearCampaignSession(),legacySessionId]);
  }else revokeCampaignSessions([legacySessionId]);
 };
 useEffect(()=>{
  const syncChoice=(event:StorageEvent)=>{
   if(event.key!==CAMPAIGN_CONSENT_KEY&&event.key!==null)return;
   const next=readCampaignConsent();if(next===trackingChoiceRef.current)return;
   trackingChoiceRef.current=next;setTrackingChoice(next);setPrivacyOpen(next==='unset');lastTrackedPath.current='';lastTrackedReferral.current='';
   const legacySessionId=clearLegacyCampaignSession();
   if(next!=='allowed')revokeCampaignSessions([clearCampaignSession(),legacySessionId]);else revokeCampaignSessions([legacySessionId]);
  };
  window.addEventListener('storage',syncChoice);return()=>window.removeEventListener('storage',syncChoice);
 },[]);
 const socials:any={facebook:Facebook,instagram:Instagram,youtube:Youtube,linkedin:Linkedin};
 return <div className="rteq-public" style={websiteThemeVariables(config.composition?.theme)}><a className="skip-content" href="#public-content" data-testid="skip-to-content">{language==='el'?'Μετάβαση στο περιεχόμενο':'Skip to content'}</a><button className="v2-mobile-toggle" data-testid="public-mobile-menu" aria-label={t('menu')} aria-expanded={open} onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>{open&&<button className="v2-menu-scrim" data-testid="public-menu-overlay" aria-label={t('close')} onClick={()=>setOpen(false)}/>}
 <aside ref={menu} className={`v2-sidebar ${open?'open':''}`} aria-label={t('navigation')}><PublicLink to="/" data-testid="brand-home-link" className="v2-logo"><img src={config.brand.logo && config.brand.logo!=="/brand/logo.png"?config.brand.logo:"/brand/rteq-logo.svg"} alt={config.brand.name} data-testid="brand-logo"/></PublicLink>
 <nav>{publicNav.filter((n:any)=>n.visible).map((n:any)=><PublicLink key={n.id} to={n.path} data-testid={`public-nav-${n.id}`} className={bare===n.path||n.path!=='/'&&bare.startsWith(n.path+'/')?'active':''}>{n.path==='/shop'||n.id==='shop'?<Store size={18} aria-hidden="true"/>:<Icon name={n.icon}/>}<span>{n.label?local(n.label):t(n.label_key)}</span></PublicLink>)}</nav>
 <div className="v2-sidebar-actions"><Link data-testid="sidebar-portal-link" className="v2-portal-button" to={user?(user.roles.some((r:string)=>!['customer','dealer'].includes(r))?'/workspace':'/portal'):'/login'}>{t('portal')}<ArrowRight size={16}/></Link><PublicLink className="v2-shop-button" data-testid="sidebar-shop-link" to="/shop"><Store size={18} aria-hidden="true"/><span>{t('shop')}</span>{count>0&&<b data-testid="sidebar-cart-count">{count}</b>}<ArrowRight size={14}/></PublicLink><PublicLink to="/cart" data-cart-dropzone="true" data-testid="public-cart-link" className="v2-cart-destination"><ShoppingCart size={16}/><span>{language==='el'?'Το καλάθι μου':'My cart'}</span><b className="v2-cart-count" data-testid="public-cart-count">{count}</b></PublicLink>
 <form className="v2-search" onSubmit={e=>{e.preventDefault();navigate(localizedPath('/search',language)+'?q='+encodeURIComponent(q));}}><Search size={15}/><input aria-label={t('search')} data-testid="public-search-input" placeholder={t('search_website')} value={q} onChange={e=>setQ(e.target.value)} maxLength={100}/><button data-testid="public-search-submit" aria-label={t('search')}><ArrowRight size={13}/></button></form>
 <button className="v2-language" data-testid="public-language-toggle" onClick={changeLanguage}><Globe2 size={16}/>{language==='en'?'EN':'ΕΛ'}<span>⌄</span></button>
 <div className="v2-socials">{footer?.socials?.map((s:any,i:number)=>{const I=socials[s.network]||Globe2;return <a href={s.url} target="_blank" rel="noopener noreferrer" key={i} data-testid={`sidebar-social-${i}`} aria-label={s.network}><I size={15}/></a>;})}</div></div></aside>
 <main id="public-content" className="v2-main"><Outlet/><StaticPageContent pageId={staticPageForPath(location.pathname,location.search)}/><footer className="v2-footer"><div className="v2-footer-top"><div className="v2-footer-brand"><img src={config.brand.logo && config.brand.logo!=="/brand/logo.png"?config.brand.logo:"/brand/rteq-logo.svg"} alt={config.brand.name} data-testid="footer-logo"/><p data-testid="footer-description">{local(footer?.description)}</p><span>{local(config.composition?.contact?.address)}</span></div>{footerColumns.map((column:any,i:number)=><div className="v2-footer-column" key={i}><h3>{local(column.title)}</h3>{column.links.map((l:any,j:number)=><PublicLink key={j} data-testid={`footer-link-${i}-${j}`} to={l.path}>{local(l.label)}</PublicLink>)}</div>)}<div className="v2-newsletter"><h3>{local(footer?.newsletter_title)}</h3><p>{local(footer?.newsletter_text)}</p>{subscribed?<p className="newsletter-success" data-testid="newsletter-success">{t('newsletter_success')}</p>:<form onSubmit={async e=>{e.preventDefault();try{await api('/public/newsletter','POST',{email,consent,language});setSubscribed(true);}catch(e){error(e);}}}><div><input data-testid="newsletter-email" type="email" required placeholder={t('email')} aria-label={t('email')} value={email} onChange={e=>setEmail(e.target.value)}/><button data-testid="newsletter-submit" aria-label={t('submit')}><ArrowRight size={18}/></button></div><label><input data-testid="newsletter-consent" type="checkbox" required checked={consent} onChange={e=>setConsent(e.target.checked)}/><span>{t('newsletter_consent')}</span></label></form>}</div></div><div className="v2-footer-bottom"><span data-testid="footer-copyright">© Copyright 2012 – {copyrightYear} | <PublicLink to="/rights-reserved" data-testid="rights-reserved-link">{language==='el'?'Με επιφύλαξη παντός δικαιώματος':'All Rights Reserved'}</PublicLink></span><div>{legalFooterLinks.map((l:any,i:number)=><PublicLink key={i} data-testid={`footer-legal-${i}`} to={l.path}>{local(l.label)}</PublicLink>)}<button data-testid="public-privacy-choices" aria-expanded={privacyOpen} aria-controls="campaign-consent" onClick={()=>setPrivacyOpen(true)}>{language==='el'?'Ρυθμίσεις απορρήτου':'Privacy choices'}</button><button data-testid="footer-language" onClick={changeLanguage}><Globe2 size={14}/>{language.toUpperCase()}</button><button className="back-to-top" data-testid="back-to-top" onClick={()=>window.scrollTo({top:0,behavior:'smooth'})} aria-label={language==='el'?'Στην κορυφή':'Back to top'}><ArrowUp size={17}/></button></div></div></footer></main>
 {bare.replace(/\/$/,'')!=='/assistant'&&<WebsiteChat key={user?.id||'guest'}/>}
 <PublicLink to="/cart" data-cart-dropzone="true" className="rteq-mobile-cart-destination" aria-label={language==='el'?'Άνοιγμα καλαθιού':'Open shopping cart'} data-testid="mobile-cart-link"><ShoppingCart size={19}/>{count>0&&<span>{count}</span>}</PublicLink>
 <PublicExperience/>
 {privacyOpen&&<aside id="campaign-consent" className="campaign-consent" aria-label={language==='el'?'Επιλογές απορρήτου':'Privacy choices'} aria-live="polite" data-testid="campaign-consent"><div><strong>{language==='el'?'Μέτρηση συνεδρίας':'Session measurement'}</strong><p>{language==='el'?'Επιτρέπετε τη μέτρηση συνεδρίας; Με την επιλογή «Αποδοχή», η RTEQ μετρά ετικέτες καμπάνιας, δημόσιες σελίδες, κλικ κοινοποίησης προϊόντων, προσθήκες στο καλάθι, έναρξη ολοκλήρωσης αγοράς και επιλέξιμες πληρωμένες παραγγελίες, μόνο σε αυτήν την καρτέλα. Αν ολοκληρωθεί αγορά, ένας προσωρινός σύνδεσμος συσχετίζει τη συνεδρία με τα ποσά πληρωμής και επιστροφών για τις αναφορές· λήγει μαζί με τη συνεδρία μετά από 30 ημέρες. Η ίδια η εγγραφή συνεδρίας δεν αποθηκεύει στοιχεία λογαριασμού, πελάτη ή αριθμό παραγγελίας. Τα αιτήματα μέτρησης στέλνουν μόνο τις εγκεκριμένες ετικέτες καμπάνιας και τον κωδικό συνεργάτη από τον σύνδεσμο. Δεν στέλνουν cookies, παραπέμποντα ή άλλες παραμέτρους URL. Τα αρχεία λήγουν μετά από 30 ημέρες. Η ανάκληση διαγράφει την τρέχουσα συνεδρία και τη σύνδεσή της με παραγγελίες. Μπορείτε να αλλάξετε την επιλογή σας από τις Ρυθμίσεις απορρήτου.':'Allow session measurement? If you choose “Allow”, RTEQ measures campaign tags, public pages, product share clicks, add-to-cart actions, checkout starts and eligible paid orders in this browser tab only. If a purchase completes, a temporary attribution link joins the anonymous session to provider-confirmed payment and refund totals for campaign reporting; the link expires with the session after 30 days. The session itself stores no account or customer details or order number. Measurement requests send only allowlisted campaign tags and the partner code from the referral link. They do not send cookies, referrers or other URL parameters. Records expire after 30 days. Withdrawing deletes the current session and removes its link from orders. You can change your choice in Privacy choices.'}</p></div><div className="campaign-consent-actions"><button type="button" data-testid="campaign-consent-decline" onClick={()=>chooseTracking('declined')}>{language==='el'?'Απόρριψη':'Decline'}</button><button type="button" data-testid="campaign-consent-allow" onClick={()=>chooseTracking('allowed')}>{language==='el'?'Αποδοχή':'Allow session measurement'}</button><button type="button" data-testid="campaign-consent-close" onClick={()=>setPrivacyOpen(false)}>{language==='el'?'Κλείσιμο':'Close'}</button></div></aside>}
 </div>;
}
