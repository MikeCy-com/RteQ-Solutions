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
 const[reveal,setReveal]=useState(false),[link,setLink]=useState('');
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
    contact_id:contactId||null,language,show_one_time_link:superAdmin&&reveal});
   if(result.one_time_link)setLink(result.one_time_link);
   toast.success(el?'Η πρόσκληση μπήκε στην ουρά email.':'Personal invitation queued for email delivery.');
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
  {policy&&!policy.smtp_ready&&<p role="alert" className="c360-gate" data-testid="customer-invitation-email-gate">{el?'Ρυθμίστε πρώτα το SMTP στις ρυθμίσεις διακομιστή. Δεν θα δημιουργηθεί πρόσκληση χωρίς email.':'SMTP and the public HTTPS URL must be configured before inviting customers. No invitation is issued without a working email setup.'}</p>}
  <div className="c360-invite-form">
   <Field label={el?'Παραλήπτης':'Recipient'}>
    <select data-testid="customer-invitation-recipient" value={contactId} onChange={e=>setContactId(e.target.value)}>
     <option value="">{el?'Κύριο email πελάτη':'Customer primary email'}</option>
     {contacts.map(contact=><option key={contact.id} value={contact.id}>{contact.name} · {contact.email}</option>)}
    </select>
   </Field>
   {superAdmin&&<label className="checkbox-label"><input type="checkbox" checked={reveal}
    onChange={e=>setReveal(e.target.checked)} data-testid="customer-invitation-reveal"/>
    {el?'Προβολή μίας χρήσης συνδέσμου για ασφαλή αντιγραφή (καταγράφεται)':'Show one-time link for secure copying (audited)'}</label>}
   <Button data-testid="customer-invitation-send" disabled={busy||!policy?.enabled||!policy?.smtp_ready} onClick={invite}>
    <MailPlus size={16}/>{el?'Αποστολή μοναδικής πρόσκλησης':'Send unique invitation'}</Button>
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
