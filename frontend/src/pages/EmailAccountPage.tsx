import React,{useEffect,useState} from 'react';
import {Link,useNavigate} from 'react-router-dom';
import {ArrowLeft,ArrowRight,Mail,ShieldCheck} from 'lucide-react';
import {useApp} from '../context';
import {publicApi} from '../api';
import {Button,Field} from '../components/Elements';
import {LanguageSwitch} from '../components/Layouts';
import {secureBrowserSessionAvailable} from '../browser-session';
import {SecureAccessRequired} from '../components/SecureAccessRequired';

export default function EmailAccountPage({mode}:{mode:'verify'|'reset'|'invite'|'match'}){
 const{config,t,language,error}=useApp();
 const navigate=useNavigate();
 const[token,setToken]=useState(()=>new URLSearchParams(window.location.hash.slice(1)).get('token')||'');
 const[email,setEmail]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState('');
 const[busy,setBusy]=useState(false),[sent,setSent]=useState(false),[deliveryAvailable,setDeliveryAvailable]=useState(true),[complete,setComplete]=useState(false),[failed,setFailed]=useState(false);
 useEffect(()=>{if(token)window.history.replaceState(null,'',window.location.pathname);},[token]);
 const verify=mode==='verify'||mode==='match';
 const invited=mode==='invite';
 const transportAvailable=secureBrowserSessionAvailable();
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();if(!transportAvailable)return;setBusy(true);
  try{
   if(verify){
    if(mode==='match'&&!token){
     await publicApi('/auth/registration-match/resend-verification','POST',{email});
     setSent(true);return;
    }
    await publicApi(mode==='match'?'/auth/registration-match/verify-email':'/auth/verify-email',
     'POST',{token});setComplete(true);setToken('');return;
   }
   if(!token){const result=await publicApi(invited?'/auth/first-login/resend':'/auth/password-reset',
    'POST',{email});setDeliveryAvailable(result.delivery_available!==false);setSent(true);return;}
   if(password!==confirmation){error({code:'PASSWORD_MISMATCH',message:t('error.PASSWORD_MISMATCH')});return;}
   await publicApi(invited?'/auth/first-login/complete':'/auth/password-reset/complete',
    'POST',{token,new_password:password,confirm_password:confirmation});
   setComplete(true);setToken('');
  }catch(e:any){setFailed(true);error(e);}finally{setBusy(false);}
 };
 const title=mode==='match'
   ?(language==='el'?'Επαλήθευση αίτησης υπάρχοντος πελάτη':'Verify existing-customer request')
   :invited?(language==='el'?'Δημιουργία κωδικού πρώτης σύνδεσης':'Create your first password')
   :verify?t('verify_email_title'):t(token?'password_reset_confirm':'password_reset_title');
 const subtitle=mode==='match'
   ?(language==='el'?'Επιβεβαιώστε το email σας. Ο διαχειριστής θα ελέγξει τη σύνδεση με το υπάρχον προφίλ.':'Confirm your email. An administrator must approve access to the existing customer profile.')
   :invited?(language==='el'?'Η πρόσβαση εγκρίθηκε. Ορίστε τον δικό σας κωδικό πρόσβασης.':'Your access was approved. Choose your own secure password.')
   :verify?t('verify_email_subtitle'):t('password_reset_subtitle');
 if(!transportAvailable)return <main className="boot-screen"><section className="auth-form-wrap"><Link to="/" aria-label={config.brand.name}><img src="/brand/rteq-logo-light.svg" alt={config.brand.name} style={{height:52,maxWidth:'100%',objectFit:'contain',marginBottom:24}}/></Link><SecureAccessRequired/><Link className="btn secondary" to="/">{t('back_to_site')}</Link></section></main>;
 return <div className="auth-page"><div className="auth-visual" style={{backgroundImage:`url(${config.brand.hero_image})`}}><Link to="/"><img src="/brand/rteq-logo.svg" alt={config.brand.name}/></Link><div><span className="eyebrow">RTEQ SOLUTIONS</span><h2>{config.content[language].hero_title}<br/><span>{config.content[language].hero_highlight}</span></h2><p>{config.content[language].hero_subtitle}</p></div><span className="auth-visual-footer">{config.content[language].location}</span></div><div className="auth-panel"><div className="auth-top"><Link to="/login"><ArrowLeft size={17}/>{t('back_to_login')}</Link><LanguageSwitch/></div><div className="auth-form-wrap"><div className="auth-symbol">{verify?<ShieldCheck size={25}/>:<Mail size={25}/>}</div><span className="eyebrow">RTEQ OS</span><h1>{title}</h1><p>{subtitle}</p>
  {complete?<div className="auth-action-result" role="status" data-testid="email-action-success"><p>{mode==='match'?(language==='el'?'Το email επαληθεύτηκε. Η αίτηση αναμένει έγκριση διαχειριστή.':'Your email is verified. The request is awaiting administrator approval.'):
   invited?(language==='el'?'Ο κωδικός δημιουργήθηκε. Μπορείτε να συνδεθείτε.':'Password created. You can now sign in.'):
   t(verify?'email_verified_success':'password_reset_success')}</p><Button onClick={()=>navigate('/login')}>{t('back_to_login')}<ArrowRight size={16}/></Button></div>
   :verify?<form onSubmit={submit} data-testid="email-verification-form">
    {token?<Button data-testid="verify-email-submit" disabled={busy}>{t(busy?'loading':'verify_email_action')}<ArrowRight size={16}/></Button>
    :mode==='match'?(sent?<p role="status" data-testid="registration-match-resend-sent">
      {language==='el'?'Αν υπάρχει εκκρεμές αίτημα, θα σταλεί νέος σύνδεσμος στο email σας.':'If a request is pending, a new verification link will be emailed.'}</p>
     :<><Field label={t('email')}><input data-testid="registration-match-resend-email" type="email"
      autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/></Field>
      <Button disabled={busy} data-testid="registration-match-resend-submit">
       {language==='el'?'Αποστολή νέου συνδέσμου':'Send a new verification link'}<ArrowRight size={16}/>
      </Button></>)
     :<p role="alert" data-testid="email-action-invalid">{t('invalid_email_action')}</p>}
   </form>
   :token?<form onSubmit={submit} data-testid="password-reset-complete-form"><Field label={t('new_password')} hint={t('password_hint')}><input data-testid="password-reset-new" type="password" autoComplete="new-password" minLength={12} maxLength={256} required value={password} onChange={e=>setPassword(e.target.value)}/></Field><Field label={t('confirm_password')}><input data-testid="password-reset-confirm" type="password" autoComplete="new-password" minLength={12} maxLength={256} required value={confirmation} onChange={e=>setConfirmation(e.target.value)}/></Field><Button data-testid="password-reset-submit" disabled={busy}>{t(busy?'loading':'password_reset_confirm')}<ArrowRight size={16}/></Button>{failed&&<p role="alert">{t('invalid_email_action')}</p>}</form>
   :sent?<p role="status" data-testid="password-reset-request-sent">{t(deliveryAvailable?'password_reset_request_sent':'email_verification_unavailable')}</p>
   :<form onSubmit={submit} data-testid="password-reset-request-form"><Field label={t('email')}><input data-testid="password-reset-email" type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/></Field><Button data-testid="password-reset-request-submit" disabled={busy}>{t(busy?'loading':'send_reset_link')}<ArrowRight size={16}/></Button></form>}
  <div className="auth-switch"><Link to="/login">{t('back_to_login')}</Link></div><div className="auth-security"><ShieldCheck size={14}/>RTEQ SOLUTIONS · SECURE ACCESS</div></div></div></div>;
}
