import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {ArrowLeft,ArrowRight,ShieldCheck,LockKeyhole} from 'lucide-react';
import {useApp} from '../context';
import {publicApi} from '../api';
import {Button,Field} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import {LanguageSwitch} from '../components/Layouts';
import {secureBrowserSessionAvailable} from '../browser-session';
import './CustomerInvitationPage.css';

function consumeInvitationFragment(){
 const value=new URLSearchParams(window.location.hash.replace(/^#/,'' )).get('token')||'';
 return value;
}

export default function CustomerInvitationPage(){
 const{language,config}=useApp();const el=language==='el';
 const[token]=useState(consumeInvitationFragment);
 useEffect(()=>{if(window.location.hash)window.history.replaceState(window.history.state,'',window.location.pathname);},[]);
 const[existing,setExisting]=useState(false);
 const[email,setEmail]=useState('');
 const[name,setName]=useState('');
 const[password,setPassword]=useState('');
 const[confirm,setConfirm]=useState('');
 const[busy,setBusy]=useState(false);
 const[done,setDone]=useState(false);
 const[error,setError]=useState<any>(null);
 const transportAvailable=secureBrowserSessionAvailable();
 const submit=async(event:React.FormEvent)=>{
  event.preventDefault();if(!token||busy||!transportAvailable)return;
  setError(null);setBusy(true);
  try{
   await publicApi('/auth/customer-invitations/accept','POST',{
    token,email,name:name||email.split('@')[0],password,confirm_password:existing?'':confirm,
    existing_account:existing,language
   });
   setDone(true);setPassword('');setConfirm('');
  }catch(err){setError(err);}finally{setBusy(false);}
 };
 return <div className="auth-page" data-testid="customer-invitation-page">
  <div className="auth-visual" style={{backgroundImage:`url(${config.brand.hero_image||'/brand/hero.jpg'})`}}>
   <Link to="/" aria-label={config.brand.name}><img src="/brand/rteq-logo.svg" alt={config.brand.name}/></Link>
   <div><span className="eyebrow">RTEQ SOLUTIONS</span>
    <h2>{el?'Η πρόσβασή σας στην RTEQ':'Your access to RTEQ'}<span>{el?' · Υπάρχων πελάτης':' · Existing customer'}</span></h2>
    <p>{el?'Ο ίδιος λογαριασμός πελάτη. Μια ασφαλής ενεργοποίηση.':'Your existing customer profile. One secure activation.'}</p>
   </div>
   <span className="auth-visual-footer">RTEQ OS · CUSTOMER PORTAL</span>
  </div>
  <div className="auth-panel">
   <div className="auth-top"><Link to="/login"><ArrowLeft size={16}/>{el?'Πίσω στη σύνδεση':'Back to login'}</Link><LanguageSwitch/></div>
   <main className="auth-form-wrap">
    <div className="auth-symbol"><ShieldCheck size={25}/></div>
    <span className="eyebrow">RTEQ SOLUTIONS · CUSTOMER PORTAL</span>
    <h1>{el?'Ενεργοποίηση πρόσβασης':'Activate your customer access'}</h1>
    <p>{el?'Συνδέστε τον λογαριασμό σας με το ήδη υπάρχον προφίλ πελάτη στην RTEQ. Δεν δημιουργείται δεύτερη καρτέλα.':'Connect your login to your existing RTEQ customer profile. No duplicate customer record will be created.'}</p>
    {!transportAvailable&&<p role="alert">{el?'Χρειάζεται ασφαλής σύνδεση HTTPS.':'A secure HTTPS connection is required.'}</p>}
    {!token&&<p role="alert">{el?'Ο σύνδεσμος ενεργοποίησης λείπει ή είναι άκυρος. Ζητήστε νέα πρόσκληση.':'Your activation token is missing. Please request another invitation.'}</p>}
    {done?<section className="auth-action-result" role="status"><ShieldCheck size={26}/>
     <h2>{el?'Η πρόσβαση ενεργοποιήθηκε':'Account access activated'}</h2>
     <p>{el?'Συνδεθείτε για να δείτε το προφίλ σας. Αν το email δεν έχει επαληθευτεί, ζητήστε επαλήθευση στο προφίλ σας πριν την έγκριση επιχείρησης.':'Sign in to see your existing customer profile. If your email is unverified, request verification in your profile before business approval.'}</p>
     <Link className="btn" to="/login">{el?'Σύνδεση':'Sign in'} <ArrowRight size={16}/></Link>
    </section>:
    <form onSubmit={submit} data-testid="customer-invitation-form" className="customer-invitation-form">
     <InlineError error={error} id="customer-invitation-error"/>
     <label className="customer-invite-switch"><input type="checkbox" checked={existing} onChange={e=>setExisting(e.target.checked)}/>{el?'Έχω ήδη λογαριασμό RTEQ':'I already have an RTEQ login'}</label>
     <Field label={el?'Email πρόσκλησης':'Invited email'}><input data-testid="customer-invite-email" type="email" autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} required/></Field>
     {!existing&&<Field label={el?'Ονοματεπώνυμο':'Your name'}><input data-testid="customer-invite-name" value={name} autoComplete="name" onChange={e=>setName(e.target.value)} required minLength={2}/></Field>}
     <Field label={existing?(el?'Τρέχων κωδικός':'Current account password'):(el?'Νέος κωδικός':'New password')}>
      <input data-testid="customer-invite-password" type="password" autoComplete={existing?'current-password':'new-password'} required minLength={existing?1:12} value={password} onChange={e=>setPassword(e.target.value)}/>
     </Field>
     {!existing&&<Field label={el?'Επιβεβαίωση κωδικού':'Confirm password'}>
      <input data-testid="customer-invite-confirm" type="password" autoComplete="new-password" required minLength={12} value={confirm} onChange={e=>setConfirm(e.target.value)}/>
     </Field>}
     <p className="customer-invite-security"><LockKeyhole size={15}/>{el?'Μία χρήση · Λήξη 48 ώρες · Ασφαλής πρόσβαση':'Single use · Expires in 48 hours · Secure access'}</p>
     <Button data-testid="customer-invite-activate" disabled={busy||!token||!transportAvailable}>{busy?(el?'Ενεργοποίηση…':'Activating…'):(el?'Ενεργοποίηση πρόσβασης':'Activate access')}<ArrowRight size={16}/></Button>
    </form>}
    <div className="auth-security"><ShieldCheck size={14}/>RTEQ SOLUTIONS · SECURE ACCESS</div>
   </main>
  </div>
 </div>;
}
