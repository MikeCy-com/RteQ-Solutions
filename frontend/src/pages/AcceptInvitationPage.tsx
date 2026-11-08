import React,{useEffect,useState} from 'react';
import {Link,useNavigate} from 'react-router-dom';
import {ArrowRight,ShieldCheck,MailCheck} from 'lucide-react';
import {publicApi} from '../api';
import {useApp} from '../context';
import {Button,Field} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import {SecureAccessRequired} from '../components/SecureAccessRequired';
import {secureBrowserSessionAvailable} from '../browser-session';

/** The invitation token stays in the URL fragment; it is never in an HTTP GET, log or referrer. */
export default function AcceptInvitationPage(){
 const{config,language}=useApp(),el=language==='el',navigate=useNavigate();
 const[token,setToken]=useState<string>(()=>new URLSearchParams(window.location.hash.replace(/^#/,'')).get('token')||'');
 const[data,setData]=useState<any>(null),[error,setError]=useState<any>(null);
 const[name,setName]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState('');
 const[busy,setBusy]=useState(false),[complete,setComplete]=useState(false);
 const secure=secureBrowserSessionAvailable();
 useEffect(()=>{
  if(!token||!secure)return;
  let mounted=true;
  publicApi('/auth/invitations/preview','POST',{token}).then(result=>{if(mounted)setData(result);}).catch(e=>{if(mounted)setError(e);});
  return()=>{mounted=false;};
 },[token,secure]);
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();if(!secure||!token||busy||!data)return;
  if(password!==confirmation){setError(new Error(el?'Οι κωδικοί δεν ταιριάζουν.':'Passwords do not match.'));return;}
  setBusy(true);setError(null);
  try{
   await publicApi('/auth/invitations/accept','POST',{token,name,password,confirm_password:confirmation});
   setComplete(true);setToken('');window.history.replaceState({},'',window.location.pathname);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 return <main className="auth-page" data-testid="portal-invitation-accept">
  <div className="auth-visual" style={{backgroundImage:`url(${config.brand.hero_image})`}}>
   <Link to="/"><img src={config.brand.logo} alt={config.brand.name}/></Link>
   <div><span className="eyebrow">RTEQ SOLUTIONS</span><h2>{el?'Ο υπάρχων λογαριασμός σας':'Your existing customer account'}</h2>
    <p>{el?'Διατηρήστε τα εργαλεία, τις άδειες και το ιστορικό σας.':'Keep your existing tools, licences and order history.'}</p></div>
  </div>
  <div className="auth-panel"><div className="auth-form-wrap">
   <span className="auth-symbol"><MailCheck size={27}/></span>
   <span className="eyebrow">RTEQ OS · {el?'ΠΡΟΣΚΛΗΣΗ':'INVITATION'}</span>
   <h1>{el?'Ενεργοποίηση πρόσβασης':'Activate your portal login'}</h1>
   {!secure?<SecureAccessRequired/>:complete?<div role="status" data-testid="invitation-accepted">
    <p>{el?'Ο λογαριασμός δημιουργήθηκε και συνδέθηκε με την υπάρχουσα καρτέλα πελάτη.':'Your login has been attached to the existing CRM customer profile.'}</p>
    <Button onClick={()=>navigate('/login')}>{el?'Σύνδεση':'Sign in'}<ArrowRight size={16}/></Button>
   </div>:<>
    <InlineError error={error} id="invitation-accept-error"/>
    {!token?<p role="alert">{el?'Χρειάζεστε έναν έγκυρο προσωπικό σύνδεσμο πρόσκλησης.':'You need a valid personal invitation link.'}</p>
     :!data&&!error?<p role="status">{el?'Έλεγχος πρόσκλησης…':'Verifying your invitation…'}</p>
     :data&&<><p>{el?'Επιχείρηση / πελάτης':'Business / customer'}: <strong data-testid="invitation-business">{data.customer_name}</strong></p>
      <p>{el?'Επιβεβαιωμένο email':'Invited email'}: <strong>{data.masked_email}</strong></p>
      <p>{el?'Το email είναι το όνομα χρήστη. Επιλέξτε όνομα εμφάνισης και προσωπικό κωδικό.':'Your email is your sign-in username. Choose a display name and a private password.'}</p>
      <form onSubmit={submit} data-testid="invitation-claim-form">
       <Field label={el?'Όνομα εμφάνισης':'Your name'}><input required minLength={2} maxLength={120} value={name}
        autoComplete="name" onChange={e=>setName(e.target.value)} data-testid="invitation-claim-name"/></Field>
       <Field label={el?'Κωδικός πρόσβασης':'Password'}><input type="password" required minLength={12} maxLength={256} autoComplete="new-password" value={password}
        onChange={e=>setPassword(e.target.value)} data-testid="invitation-claim-password"/></Field>
       <Field label={el?'Επιβεβαίωση κωδικού':'Confirm password'}><input type="password" required minLength={12} maxLength={256} autoComplete="new-password" value={confirmation}
        onChange={e=>setConfirmation(e.target.value)} data-testid="invitation-claim-confirm"/></Field>
       <Button disabled={busy}>{el?'Ενεργοποίηση':'Activate my account'}<ArrowRight size={16}/></Button>
      </form>
     </>}
    </>}
   <div className="auth-security"><ShieldCheck size={14}/>RTEQ SOLUTIONS · {el?'ΑΣΦΑΛΗΣ ΠΡΟΣΒΑΣΗ':'SECURE ACCESS'}</div>
   <div className="auth-switch"><Link to="/login">{el?'Έχετε ήδη λογαριασμό; Σύνδεση':'Already have a login? Sign in'}</Link></div>
  </div></div>
 </main>;
}
