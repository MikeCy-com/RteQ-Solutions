import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Notice,Badge} from './Elements';
import '../administration-integrations.css';

export default function DeliveryProviderSettings(){
 const {language,user,error}=useApp(),el=language==='el';
 const [data,setData]=useState<any>(null);
 const [smtp,setSmtp]=useState<any>({}),[twilio,setTwilio]=useState<any>({});
 const [proof,setProof]=useState({current_password:'',current_code:''});
 const [busy,setBusy]=useState(false),[action,setAction]=useState(''),[message,setMessage]=useState('');
 const allowed=user.roles.some((r:string)=>r==='super_admin'||r==='admin')&&user.permissions.includes('settings.write');
 const load=()=>api('/settings/delivery').then((d:any)=>{
  setData(d);setSmtp({host:d.smtp.host||'',port:d.smtp.port||587,security:d.smtp.security||'starttls',sender:d.smtp.sender||'',username:d.smtp.username||'',password:'',clear_password:false});
  setTwilio({account_sid:d.twilio.account_sid||'',sender_number:d.twilio.sender_number||'',messaging_service_sid:d.twilio.messaging_service_sid||'',auth_token:'',clear_token:false});
 }).catch(error);
 useResourceEffect(()=>{if(allowed)load();},[allowed]);
 const confirm=async(e:React.FormEvent)=>{
  e.preventDefault();if(!data)return;setBusy(true);setMessage('');
  try{
   if(action==='smtp')await api('/settings/delivery/smtp','PUT',{...smtp,password:smtp.password||null,revision:data.smtp.revision,...proof});
   else if(action==='twilio')await api('/settings/delivery/twilio','PUT',{...twilio,auth_token:twilio.auth_token||null,revision:data.twilio.revision,...proof});
   else if(action==='verify-smtp'||action==='verify-twilio'){const key=action.split('-')[1];await api('/settings/delivery/'+key+'/verify','POST',{revision:data[key].revision,...proof});}
   else if(action==='smtp-test')await api('/settings/delivery/smtp/test-email','POST',{revision:data.smtp.revision,...proof});
   else if(action==='enable'||action==='disable')await api('/settings/delivery/events/email','PUT',{revision:data.event_email.revision,enabled:action==='enable',...proof});
   await load();setAction('');setProof({current_password:'',current_code:''});setMessage(el?'Οι ρυθμίσεις ενημερώθηκαν.':'Settings updated.');
  }catch(exc){error(exc);}finally{setBusy(false);}
 };
 if(!allowed)return <Notice>{el?'Απαιτείται πρόσβαση διαχειριστή.':'Administrator permission required.'}</Notice>;
 if(!data)return <p role="status">{el?'Φόρτωση…':'Loading provider settings…'}</p>;
 return <section className="delivery-settings-page" data-testid="delivery-settings">
  <h2>{el?'Email και SMS · Πάροχοι':'Email & SMS providers'}</h2>
  <p>{el?'Τα μυστικά κρυπτογραφούνται στον διακομιστή και δεν επιστρέφονται στο πρόγραμμα περιήγησης.':'Provider secrets are encrypted on the server and never returned to the browser.'}</p>
  <div className="integration-directory">
   <article><h3>SMTP · Email</h3><Badge value={data.smtp.validated?'verified':'pending'}/>
    <div className="delivery-settings-actions"><Button type="button" variant="secondary" data-testid="smtp-hostinger-preset" onClick={()=>setSmtp((previous:any)=>({...previous,host:"smtp.hostinger.com",port:465,security:"ssl",username:previous.sender||previous.username,password:"",clear_password:false}))}>Hostinger Email · SSL 465</Button><Button type="button" variant="secondary" onClick={()=>setSmtp((previous:any)=>({...previous,host:"smtp.hostinger.com",port:587,security:"starttls",username:previous.sender||previous.username,password:"",clear_password:false}))}>STARTTLS 587</Button></div>
    <p>{el?"Για Hostinger χρησιμοποιήστε την πλήρη διεύθυνση του γραμματοκιβωτίου ως αποστολέα και όνομα χρήστη. Αποθηκεύστε, επαληθεύστε και στείλτε δοκιμαστικό email.":"For Hostinger use the full mailbox address as sender and username. Save, verify the connection, then send a test email."}</p>
    {data.smtp.test_sent_at&&<p>{el?"Τελευταία επιτυχής δοκιμή":"Last successful test"}: {new Date(data.smtp.test_sent_at).toLocaleString()}</p>}
    <Field label="SMTP hostname"><input data-testid="smtp-host" value={smtp.host} onChange={e=>setSmtp({...smtp,host:e.target.value})} placeholder="smtp.example.com"/></Field>
    <Field label="Port"><input type="number" value={smtp.port} min={1} max={65535} onChange={e=>setSmtp({...smtp,port:Number(e.target.value)})}/></Field>
    <Field label="TLS security"><select value={smtp.security} onChange={e=>setSmtp({...smtp,security:e.target.value})}><option value="starttls">STARTTLS</option><option value="ssl">SSL</option></select></Field>
    <Field label="Sender email"><input type="email" value={smtp.sender} onChange={e=>setSmtp({...smtp,sender:e.target.value})}/></Field>
    <Field label="Username"><input autoComplete="username" value={smtp.username} onChange={e=>setSmtp({...smtp,username:e.target.value})}/></Field>
    <Field label={data.smtp.password_configured?'Replace password':'Password'}><input type="password" autoComplete="new-password" value={smtp.password} onChange={e=>setSmtp({...smtp,password:e.target.value})} placeholder={data.smtp.password_configured?'••••••':''}/></Field>
    <div className="delivery-settings-actions"><Button onClick={()=>setAction('smtp')}>{el?'Αποθήκευση SMTP':'Save SMTP'}</Button><Button variant="secondary" onClick={()=>setAction('verify-smtp')} disabled={!data.smtp.host}>{el?'Έλεγχος σύνδεσης':'Verify connection'}</Button><Button variant="secondary" onClick={()=>setAction('smtp-test')} disabled={!data.smtp.validated}>{el?'Αποστολή δοκιμαστικού email':'Send test email to my account'}</Button></div>
   </article>
   <article><h3>Twilio · SMS</h3><Badge value={data.twilio.validated?'verified':'pending'}/>
    <Field label="Account SID"><input data-testid="twilio-sid" value={twilio.account_sid} onChange={e=>setTwilio({...twilio,account_sid:e.target.value})} placeholder="AC..."/></Field>
    <Field label="Sender number (+country)"><input value={twilio.sender_number} onChange={e=>setTwilio({...twilio,sender_number:e.target.value})} placeholder="+357..."/></Field>
    <Field label="Messaging Service SID"><input value={twilio.messaging_service_sid} onChange={e=>setTwilio({...twilio,messaging_service_sid:e.target.value})} placeholder="MG..."/></Field>
    <Field label={data.twilio.token_configured?'Replace auth token':'Auth token'}><input type="password" autoComplete="new-password" value={twilio.auth_token} onChange={e=>setTwilio({...twilio,auth_token:e.target.value})} placeholder={data.twilio.token_configured?'••••••':''}/></Field>
    <div className="delivery-settings-actions"><Button onClick={()=>setAction('twilio')}>{el?'Αποθήκευση Twilio':'Save Twilio'}</Button><Button variant="secondary" onClick={()=>setAction('verify-twilio')} disabled={!data.twilio.token_configured}>{el?'Έλεγχος λογαριασμού':'Verify account'}</Button></div>
    <p>{el?'Η επαλήθευση λογαριασμού δεν ενεργοποιεί SMS marketing.':'Account verification does not enable SMS marketing.'}</p>
    <div data-testid="sms-compliance-status">
     <strong>{el?'Αποστολή SMS: ΑΠΕΝΕΡΓΟΠΟΙΗΜΕΝΗ':'SMS sending: DISABLED'}</strong>
     <ul>
      {[
       ['verified_phone_ownership',el?'Επαλήθευση αριθμού':'Phone ownership verification'],
       ['verified_sms_consent',el?'Επιβεβαιωμένη συγκατάθεση SMS':'Verified SMS-specific consent'],
       ['stop_start_webhook_tested',el?'Δοκιμές STOP / START':'STOP / START webhook testing'],
       ['sandbox_delivery_tested',el?'Δοκιμές SMS sandbox':'SMS sandbox delivery testing'],
      ].map(([key,label])=><li key={key}>{label}: {data.twilio.sms_release_gates?.[key]?(el?'Ολοκληρώθηκε':'Complete'):(el?'Εκκρεμεί':'Pending')}</li>)}
     </ul>
    </div>
   </article>
  </div>
  <article className="delivery-settings-policy">
   <h3>{el?'Αποστολές email εκδηλώσεων':'Event registration emails'}</h3>
   <p>{el?'Ενεργοποιήστε μόνο μετά από δοκιμές με ελεγχόμενους παραλήπτες. Προωθητικό marketing και SMS παραμένουν απενεργοποιημένα.':'Enable after controlled delivery tests. Promotional marketing and SMS remain disabled.'}</p>
   {data.smtp.test_sent_at&&<p>{el?'Τελευταία επιτυχής δοκιμή':'Last successful test'}: {new Date(data.smtp.test_sent_at).toLocaleString()}</p>}
   <strong>{el?'Πραγματική κατάσταση':'Effective status'}: {data.event_email.effective_enabled?'ON':'OFF'}</strong>
   <p>{el?'Διακόπτης περιβάλλοντος':'Environment override'}: {data.event_email.environment_override}</p>
   <div className="delivery-settings-actions"><Button disabled={!data.smtp.validated||data.event_email.enabled} onClick={()=>setAction('enable')}>{el?'Ενεργοποίηση email':'Enable emails'}</Button><Button variant="secondary" disabled={!data.event_email.enabled} onClick={()=>setAction('disable')}>{el?'Απενεργοποίηση':'Disable emails'}</Button></div>
  </article>
  {action&&<div className="delivery-settings-confirm" role="dialog" aria-modal="true" aria-label="Confirm administrator settings"><form onSubmit={confirm}>
   <h3>{el?'Έγκριση διαχειριστή':'Administrator authorization'}</h3>
   <p>{el?'Δώστε τον κωδικό και MFA για να συνεχίσετε.':'Enter your password and MFA code to authorize.'}</p>
   <Field label={el?'Κωδικός':'Current password'}><input required autoComplete="current-password" type="password" value={proof.current_password} onChange={e=>setProof({...proof,current_password:e.target.value})}/></Field>
   <Field label="MFA"><input autoComplete="one-time-code" value={proof.current_code} onChange={e=>setProof({...proof,current_code:e.target.value})}/></Field>
   <div className="delivery-settings-actions"><Button type="button" variant="secondary" onClick={()=>{setAction('');setProof({current_password:'',current_code:''});}}>{el?'Άκυρο':'Cancel'}</Button><Button type="submit" disabled={busy}>{busy?(el?'Έλεγχος…':'Checking…'):(el?'Επιβεβαίωση':'Confirm')}</Button></div>
  </form></div>}
  {message&&<p role="status">{message}</p>}
 </section>;
}
