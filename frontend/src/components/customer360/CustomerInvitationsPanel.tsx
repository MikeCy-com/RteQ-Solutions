import '../../portal-invitations.css';
import React,{useState} from 'react';
import {MailPlus,Copy,RefreshCcw,XCircle} from 'lucide-react';
import {useApp} from '../../context';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,Field} from '../Elements';
import {InlineError} from '../InlineError';
import {toast} from 'sonner';

/** Individual invitation actions do not modify the imported CRM customer record. */
export default function CustomerInvitationsPanel({cid,version=0}:{cid:string;version?:number}){
 const{language,user}=useApp(),el=language==='el',superAdmin=user.roles.includes('super_admin');
 const[rows,setRows]=useState<any[]>([]),[contacts,setContacts]=useState<any[]>([]);
 const[policy,setPolicy]=useState<any>(null),[contactId,setContactId]=useState('');
 const[reveal,setReveal]=useState(false),[delivery,setDelivery]=useState('email'),[link,setLink]=useState('');
 const[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null);
 const load=()=>Promise.all([
  api(`/customers/${cid}/portal-invitations`),
  api(`/customers/${cid}/360/records/contacts?limit=100`),
  api('/admin/customer-invitations/settings')
 ]).then(([invites,contactRows,settings])=>{setRows(invites);setContacts(contactRows);setPolicy(settings);}).catch(setFailure);
 useResourceEffect(()=>{setLink('');load();},[cid,version]);
 const invite=async()=>{
  setBusy(true);setFailure(null);setLink('');
  try{
   const result=await api(`/customers/${cid}/portal-invitations`,'POST',{
    contact_id:contactId||null,language,delivery,show_one_time_link:superAdmin&&reveal});
   if(result.one_time_link)setLink(result.one_time_link);
   toast.success(delivery==='manual'?(el?'Δημιουργήθηκε ένας μοναδικός σύνδεσμος. Αντιγράψτε τον τώρα.':'Unique manual link created. Copy it now.'):(el?'Η πρόσκληση μπήκε στην ουρά email.':'Personal invitation queued for email delivery.'));
   await load();
  }catch(e){setFailure(e);}finally{setBusy(false);}
 };
 const revoke=async(id:string)=>{
  const reason=window.prompt(el?'Αιτιολογία ανάκλησης (τουλάχιστον 5 χαρακτήρες)':'Reason for revocation (at least 5 characters)');
  if(!reason||reason.trim().length<5)return;
  setBusy(true);setFailure(null);
  try{await api(`/customers/${cid}/portal-invitations/${id}/revoke`,'POST',{reason});setLink('');await load();}
  catch(e){setFailure(e);}finally{setBusy(false);}
 };
 return <section className="c360-invitations" data-testid="customer-invitation-panel">
  <div className="c360-section-top"><div><h2>{el?'Πρόσκληση στην πύλη πελάτη':'Customer portal invitations'}</h2>
   <p>{el?'Προσκαλέστε την επιχείρηση ή επαφή να ορίσει προσωπικό κωδικό για την υπάρχουσα καρτέλα πελάτη.':'Send a unique one-time setup link to the business or its contact. Existing tools, licences, invoices and history remain in this customer record.'}</p></div>
   <Button type="button" variant="secondary small" onClick={load}><RefreshCcw size={15}/>{el?'Ανανέωση':'Refresh'}</Button></div>
  <InlineError error={failure} id="customer-invitation-error"/>
  {policy&&!policy.smtp_ready&&<p role="alert" className="c360-gate" data-testid="customer-invitation-email-gate">{el?'Το SMTP δεν είναι ρυθμισμένο. Ο υπερδιαχειριστής μπορεί να δημιουργήσει σύνδεσμο χειροκίνητα και να τον κοινοποιήσει με ασφάλεια.':'SMTP is unavailable. Super Admin can create a manual one-time link and share it securely instead.'}</p>}
  <div className="c360-invite-form">
   <Field label={el?'Παραλήπτης':'Recipient'}>
    <select data-testid="customer-invitation-recipient" value={contactId} onChange={e=>setContactId(e.target.value)}>
     <option value="">{el?'Κύριο email πελάτη':'Customer primary email'}</option>
     {contacts.map(contact=><option key={contact.id} value={contact.id}>{contact.name} · {contact.email}</option>)}
    </select>
   </Field>
   {superAdmin&&<Field label={el?'Τρόπος αποστολής':'Delivery method'}>
    <select data-testid="customer-invitation-delivery" value={delivery} onChange={e=>setDelivery(e.target.value)}>
     <option value="email" disabled={!policy?.smtp_ready}>{el?'Αποστολή email':'Send by email'}</option>
     <option value="manual">{el?'Δημιουργία συνδέσμου για ασφαλή κοινοποίηση':'Generate manual link for secure sharing'}</option>
    </select>
   </Field>}
   {superAdmin&&delivery==='email'&&<label className="checkbox-label"><input type="checkbox" checked={reveal}
    onChange={e=>setReveal(e.target.checked)} data-testid="customer-invitation-reveal"/>
    {el?'Προβολή μίας χρήσης συνδέσμου για ασφαλή αντιγραφή (καταγράφεται)':'Show one-time link for secure copying (audited)'}</label>}
   <Button data-testid="customer-invitation-send" disabled={busy||!policy?.enabled||(delivery==='email'&&!policy?.smtp_ready)} onClick={invite}>
    <MailPlus size={16}/>{delivery==='manual'?(el?'Δημιουργία μοναδικού συνδέσμου':'Generate unique link'):(el?'Αποστολή μοναδικής πρόσκλησης':'Send unique invitation')}</Button>
  </div>
  {link&&<div className="c360-invite-secret" data-testid="customer-invitation-copy">
   <strong>{el?'Αντιγράψτε τώρα — ο σύνδεσμος δεν θα εμφανιστεί ξανά.':'Copy now — the link will not be shown again.'}</strong>
   <div><input aria-label="One-time invitation link" readOnly value={link}/>
   <Button variant="secondary small" onClick={()=>navigator.clipboard.writeText(link)}><Copy size={15}/>{el?'Αντιγραφή':'Copy'}</Button></div>
  </div>}
  <h3>{el?'Ιστορικό προσκλήσεων':'Invitation history'}</h3>
  {rows.length?<div className="c360-invite-history">{rows.map(item=><article key={item.id} data-testid={`customer-invitation-${item.id}`}>
   <div><strong>{item.email}</strong><p>{item.status} · {item.delivery||'queued'} · {new Date(item.created_at).toLocaleDateString(el?'el-GR':'en-GB')}</p></div>
   {item.status==='pending'&&<Button type="button" variant="secondary small" disabled={busy} onClick={()=>revoke(item.id)}>
    <XCircle size={14}/>{el?'Ανάκληση':'Revoke'}</Button>}
  </article>)}</div>:<p>{el?'Δεν έχουν σταλεί προσκλήσεις.':'No invitations sent yet.'}</p>}
 </section>;
}
