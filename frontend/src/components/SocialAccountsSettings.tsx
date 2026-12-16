import React,{useState} from 'react';
import {useSearchParams} from 'react-router-dom';
import {ExternalLink,Facebook,Linkedin,Music2,RefreshCw,ShieldCheck,Unplug,Users} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Button,Empty,Modal,Notice} from './Elements';
import './SocialAccountsSettings.css';

type Provider={provider:string;name:string;platforms:string[];scopes:string[];approval_note:string;configured:boolean;redirect_uri:string};
type SocialAccount={id:string;provider:string;platform:string;external_id:string;name:string;avatar_url?:string;scopes:string[];status:string;connected_at:string;token_expires_at?:string|null;token_expired?:boolean;publish_ready?:boolean;engagement_ready?:boolean;capabilities:{publish:boolean;comments:boolean;insights:boolean;advertising:boolean}};
type AccountData={providers:Provider[];accounts:SocialAccount[]};

const providerCopy:any={
 meta:{title:'Meta',description:'Connect Facebook Pages and Instagram Business or Creator accounts that are linked to a Facebook Page.',icon:Facebook},
 linkedin:{title:'LinkedIn',description:'Connect a LinkedIn member profile for approved member publishing. Organization publishing requires separate LinkedIn access.',icon:Linkedin},
 tiktok:{title:'TikTok',description:'Connect a TikTok profile for the Content Posting API. Public posting requires app approval and audit.',icon:Music2},
};
const platformCopy:any={facebook:'Facebook Page',instagram:'Instagram Business',linkedin:'LinkedIn profile',tiktok:'TikTok profile'};
const reasonCopy:any={
 invalid_state:'The authorization request expired or could not be verified. Please connect again.',
 authorization_declined:'The provider authorization was cancelled or declined.',
 provider_not_configured:'The provider credentials are not configured on the RTEQ API.',
 provider_connection_failed:'The provider could not complete the connection. Check the app permissions and callback URL.',
};

export default function SocialAccountsSettings(){
 const{language,error}=useApp();
 const el=language==='el';
 const[params,setParams]=useSearchParams();
 const[data,setData]=useState<AccountData>({providers:[],accounts:[]});
 const[loading,setLoading]=useState(true),[busyProvider,setBusyProvider]=useState(''),[busyDisconnect,setBusyDisconnect]=useState(false),[disconnect,setDisconnect]=useState<SocialAccount|null>(null);
 const tr=(en:string,gr:string)=>el?gr:en;
 const load=async()=>{setLoading(true);try{setData(await api<AccountData>('/sales/social/accounts'));}catch(exception){error(exception);}finally{setLoading(false);}};
 useResourceEffect(()=>{void load();},[]);
 useResourceEffect(()=>{
  const status=params.get('social');
  if(!status)return;
  const provider=params.get('provider')||'';
  const reason=params.get('reason')||'';
  if(status==='connected')toast.success(tr('Social account connected.','Ο λογαριασμός κοινωνικού δικτύου συνδέθηκε.'));
  else toast.error(reasonCopy[reason]||tr('Social account connection failed.','Η σύνδεση του λογαριασμού απέτυχε.'));
  const next=new URLSearchParams(params);next.delete('social');next.delete('provider');next.delete('reason');setParams(next,{replace:true});
  if(status==='connected')void load();
 },[params.toString()]);
 useResourceEffect(()=>{
  const onMessage=(event:MessageEvent)=>{
   if(event.origin!==window.location.origin||event.data?.type!=='rteq-social-oauth')return;
   setBusyProvider('');
   if(event.data.status==='connected'){
    toast.success(tr('Social account connected.','Ο λογαριασμός κοινωνικού δικτύου συνδέθηκε.'));
    void load();
   }else{
    toast.error(reasonCopy[event.data.reason]||tr('Social account connection failed.','Η σύνδεση του λογαριασμού απέτυχε.'));
   }
  };
  window.addEventListener('message',onMessage);
  return()=>window.removeEventListener('message',onMessage);
 },[language]);
 const connect=async(provider:string)=>{
  setBusyProvider(provider);
  // Open the window synchronously from the click so browser popup blockers
  // allow the provider's own authorization/consent screen to appear.
  const popup=window.open('about:blank','rteq-social-oauth','popup,width=620,height=760,resizable,scrollbars');
  let closeWatch:number|undefined;
  if(popup)closeWatch=window.setInterval(()=>{if(popup.closed){window.clearInterval(closeWatch);setBusyProvider('');}},500);
  try{
   const result=await api<{authorization_url:string}>('/sales/social/oauth/'+provider+'/start','POST');
   if(popup&&!popup.closed)popup.location.href=result.authorization_url;
   else window.location.assign(result.authorization_url);
  }catch(exception){
   if(closeWatch)window.clearInterval(closeWatch);
   popup?.close();error(exception);setBusyProvider('');
  }
 };
 const disconnectAccount=async()=>{
  if(!disconnect)return;setBusyDisconnect(true);
  try{await api('/sales/social/accounts/'+encodeURIComponent(disconnect.id),'DELETE');setDisconnect(null);await load();toast.success(tr('RTEQ connection removed.','Η σύνδεση αφαιρέθηκε από το RTEQ.'));}
  catch(exception){error(exception);}finally{setBusyDisconnect(false);}
 };
 const copyCallback=async(value:string)=>{
  try{await navigator.clipboard.writeText(value);toast.success(tr('Callback URL copied.','Το URL επιστροφής αντιγράφηκε.'));}
  catch{toast.error(tr('Clipboard access is unavailable.','Η πρόσβαση στο πρόχειρο δεν είναι διαθέσιμη.'));}
 };
 const capabilityLabel=(key:string)=>({
  publish:tr('Publishing','Δημοσίευση'),
  comments:tr('Comments','Σχόλια'),
  insights:tr('Insights','Στατιστικά'),
  advertising:tr('Advertising','Διαφημίσεις'),
 } as any)[key]||key;
 return <section className="social-account-settings" data-testid="social-account-settings">
  <header className="social-account-heading"><div><span className="eyebrow">{tr('Provider connections','Συνδέσεις παρόχων')}</span><h2>{tr('Social Accounts','Λογαριασμοί κοινωνικών δικτύων')}</h2><p>{tr('Connect each platform once. RTEQ stores encrypted access tokens and exposes only the account details and permissions needed by the Social Commerce workspace.','Συνδέστε κάθε πλατφόρμα μία φορά. Το RTEQ αποθηκεύει κρυπτογραφημένα tokens και εμφανίζει μόνο τα στοιχεία λογαριασμού και τα δικαιώματα που χρειάζεται το Social Commerce.')}</p></div><Button variant="secondary small" disabled={loading} onClick={()=>void load()}><RefreshCw size={14}/>{tr('Refresh','Ανανέωση')}</Button></header>
  <Notice>{tr('Authorization is completed on the provider website. RTEQ never asks for your social-media password. Provider app approval, granted scopes and account type determine which publishing, comment, analytics or advertising actions are available.','Η εξουσιοδότηση γίνεται στον ιστότοπο του παρόχου. Το RTEQ δεν ζητά τον κωδικό πρόσβασης των κοινωνικών δικτύων σας. Η έγκριση της εφαρμογής, τα δικαιώματα και ο τύπος λογαριασμού καθορίζουν ποιες ενέργειες δημοσίευσης, σχολίων, στατιστικών ή διαφήμισης είναι διαθέσιμες.')}</Notice>
  <div className="social-provider-grid">
   {data.providers.map(provider=>{
    const copy=providerCopy[provider.provider]||{title:provider.name,description:'',icon:Users};const Glyph=copy.icon;
    const accounts=data.accounts.filter(account=>account.provider===provider.provider);
    return <article className="social-provider-card" key={provider.provider} data-testid={'social-provider-'+provider.provider}>
     <header><span className={'social-provider-icon '+provider.provider}><Glyph size={22}/></span><div><h3>{copy.title}</h3><p>{copy.description}</p></div><Badge value={provider.configured?'configured':'inactive'}/></header>
     <div className="social-provider-scopes"><strong>{tr('Requested permissions','Ζητούμενα δικαιώματα')}</strong><div>{provider.scopes.map(scope=><code key={scope}>{scope}</code>)}</div></div>
     <p className="social-provider-approval">{provider.approval_note}</p>
     {provider.configured?<div className="social-provider-connection-actions"><Button data-testid={'social-connect-'+provider.provider} disabled={!!busyProvider} onClick={()=>void connect(provider.provider)}>{busyProvider===provider.provider?tr('Opening provider…','Άνοιγμα παρόχου…'):tr('Connect account','Σύνδεση λογαριασμού')}<ExternalLink size={14}/></Button><button type="button" className="social-callback-copy" onClick={()=>void copyCallback(provider.redirect_uri)}>{tr('Copy callback URL','Αντιγραφή callback URL')}</button></div>:<div className="social-provider-not-configured"><strong>{tr('App credentials required','Απαιτούνται στοιχεία εφαρμογής')}</strong><p>{tr('Add the app ID/key and secret to the private Hostinger API environment, then recreate the API container. Never add these secrets to the frontend or GitHub.','Προσθέστε το App ID/Key και το Secret στο ιδιωτικό περιβάλλον API του Hostinger και αναδημιουργήστε το API container. Μην προσθέσετε αυτά τα μυστικά στο frontend ή στο GitHub.')}</p></div>}
     <div className="social-provider-accounts"><div className="social-provider-accounts-heading"><strong>{tr('Connected accounts','Συνδεδεμένοι λογαριασμοί')}</strong><span>{accounts.length}</span></div>
      {accounts.length?accounts.map(account=><div className="social-connected-account" key={account.id} data-testid={'social-account-'+account.id}>
       <div className="social-connected-avatar">{account.avatar_url?<img src={account.avatar_url} alt=""/>:<Glyph size={18}/>}</div>
       <div className="social-connected-copy"><strong>{account.name}</strong><Badge value={account.token_expired?'expired':account.status}/><small>{platformCopy[account.platform]||account.platform} · ID {account.external_id}</small><small>{tr('Provider-granted permissions (not feature readiness)','Δικαιώματα παρόχου (όχι ετοιμότητα λειτουργιών)')}</small><div className="social-account-capabilities">{Object.entries(account.capabilities||{}).map(([key,value])=><span key={key} className={value?'is-enabled':'is-disabled'}><i/>{capabilityLabel(key)}</span>)}</div><small>{account.publish_ready?tr('Facebook link publishing: ready','Δημοσίευση συνδέσμου Facebook: έτοιμη'):tr('Direct publishing: not enabled','Άμεση δημοσίευση: μη ενεργή')}</small><small>{account.engagement_ready?tr('Facebook engagement: ready','Αλληλεπίδραση Facebook: έτοιμη'):tr('Engagement: unavailable','Αλληλεπίδραση: μη διαθέσιμη')}</small></div>
       <Button variant="secondary small" disabled={busyDisconnect} onClick={()=>setDisconnect(account)}><Unplug size={14}/>{tr('Disconnect','Αποσύνδεση')}</Button>
      </div>):<p className="social-no-accounts">{tr('No accounts connected for this provider yet.','Δεν υπάρχουν ακόμη συνδεδεμένοι λογαριασμοί για αυτόν τον πάροχο.')}</p>}
     </div>
    </article>;
   })}
  </div>
  {!loading&&!data.providers.length&&<Empty title={tr('No social providers available','Δεν υπάρχουν διαθέσιμοι πάροχοι')} detail={tr('The social provider connection settings could not be loaded.','Δεν ήταν δυνατή η φόρτωση των ρυθμίσεων σύνδεσης.')}/>}
  <section className="social-account-security"><ShieldCheck size={19}/><div><strong>{tr('Security and access','Ασφάλεια και πρόσβαση')}</strong><p>{tr('Only roles with the sales.social.manage permission can connect or disconnect accounts. Access tokens and refresh tokens are encrypted at rest; they are never returned to the browser. Disconnecting removes the stored RTEQ credential. To revoke the app permission itself, also remove RTEQ from the provider account’s connected-app settings.','Μόνο ρόλοι με το δικαίωμα sales.social.manage μπορούν να συνδέουν ή να αποσυνδέουν λογαριασμούς. Τα access και refresh tokens κρυπτογραφούνται και δεν επιστρέφονται ποτέ στο πρόγραμμα περιήγησης. Η αποσύνδεση αφαιρεί το αποθηκευμένο credential από το RTEQ. Για πλήρη ανάκληση της άδειας της εφαρμογής, αφαιρέστε επίσης το RTEQ από τις ρυθμίσεις συνδεδεμένων εφαρμογών του παρόχου.')}</p></div></section>
  {loading&&<p role="status">{tr('Loading social connections…','Φόρτωση συνδέσεων κοινωνικών δικτύων…')}</p>}
  <Modal open={!!disconnect} onClose={()=>!busyDisconnect&&setDisconnect(null)} title={tr('Disconnect social account','Αποσύνδεση λογαριασμού')} description={tr('The stored RTEQ token will be deleted. This does not revoke the app from the provider account settings.','Το αποθηκευμένο token του RTEQ θα διαγραφεί. Αυτό δεν ανακαλεί την εφαρμογή από τις ρυθμίσεις του παρόχου.')}><p>{disconnect?.name} · {platformCopy[disconnect?.platform||'']||disconnect?.platform}</p><div className="form-actions"><Button variant="secondary" disabled={busyDisconnect} onClick={()=>setDisconnect(null)}>{tr('Cancel','Ακύρωση')}</Button><Button disabled={busyDisconnect} onClick={()=>void disconnectAccount()}>{busyDisconnect?tr('Disconnecting…','Αποσύνδεση…'):tr('Confirm disconnect','Επιβεβαίωση αποσύνδεσης')}</Button></div></Modal>
 </section>;
}
