import React,{useState,useEffect} from 'react';
import {Mail,ShieldCheck,LockKeyhole,RefreshCw} from 'lucide-react';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Button} from '../Elements';
import {InlineError} from '../InlineError';
import './CustomerInvitePanel.css';

type Customer={status?:string;customer_type?:string;portal_enabled?:boolean;onboarding_state?:string};
type Contact={id:string;name:string;email:string;portal_user_id?:string|null;portal_permissions?:string[]};
type Invite={id:string;contact_id:string;email:string;status:string;delivery_status:string;expires_at:string;sent_at?:string};

export default function CustomerInvitePanel({cid,customer,onAddContact}:{cid:string;customer:Customer;onAddContact?:()=>void}){
 const{language}=useApp();const el=language==='el';
 const[contacts,setContacts]=useState<Contact[]>([]);
 const[invitations,setInvitations]=useState<Invite[]>([]);
 const[manual,setManual]=useState(false);
 const[confirm,setConfirm]=useState(false);
 const[link,setLink]=useState('');
 const[deliveryAvailable,setDeliveryAvailable]=useState(false);
 const[selected,setSelected]=useState('');
 const[busy,setBusy]=useState(false);
 const[error,setError]=useState<any>(null);
 const[message,setMessage]=useState('');
 const[revision,setRevision]=useState(0);
 useResourceEffect(()=>{
  let live=true;
  Promise.all([api<Contact[]>(`/customers/${cid}/360/records/contacts`),api<{invitations:Invite[];delivery_available:boolean;manual_available?:boolean}>(`/customers/${cid}/360/invitations`)])
   .then(([people,data])=>{if(!live)return;setContacts(people);setInvitations(data.invitations||[]);setDeliveryAvailable(!!data.delivery_available);setManual(!!data.manual_available);})
   .catch(e=>{if(live)setError(e);});
  return()=>{live=false;};
 },[cid,revision]);
 const customerReady=customer.status==='active'&&customer.portal_enabled!==false&&
  customer.onboarding_state!=='pending'&&['business','individual'].includes(customer.customer_type||'');
 const customerBlock=customer.status!=='active'
   ?(el?'Ο πελάτης πρέπει να είναι ενεργός πριν σταλεί πρόσκληση.':'Activate this customer before sending invitations.')
   :customer.portal_enabled===false
   ?(el?'Η πρόσβαση στην πύλη είναι απενεργοποιημένη. Ενεργοποιήστε την στις Ρυθμίσεις πελάτη.':'Portal access is disabled. Enable it in the customer Settings section before inviting.')
   :customer.onboarding_state==='pending'
   ?(el?'Η δημιουργία του πελάτη δεν έχει ολοκληρωθεί.':'Complete customer onboarding before inviting.')
   :!['business','individual'].includes(customer.customer_type||'')
   ?(el?'Καθορίστε πρώτα αν ο πελάτης είναι ιδιώτης ή επιχείρηση.':'Classify this customer as an individual or business before inviting.')
   :'';
 const eligible=contacts.filter(c=>c.email&&!c.portal_user_id);
 const current=eligible.find(c=>c.id===selected);
 const contactReady=Boolean(current?.portal_permissions?.includes('customer.read'));
 const resend=Boolean(current&&invitations.some(inv=>inv.contact_id===current.id&&inv.status==='pending'&&inv.expires_at>new Date().toISOString()));
 useEffect(()=>{
  if(!link)return;
  const timer=window.setTimeout(()=>setLink(''),120000);
  return()=>window.clearTimeout(timer);
 },[link]);
 const createLink=async(event:React.FormEvent<HTMLFormElement>)=>{
  event.preventDefault();
  if(!current||busy||!customerReady||!contactReady||!manual)return;
  const form=new FormData(event.currentTarget);
  event.currentTarget.reset();
  setBusy(true);setError(null);setMessage('');setLink('');
  try{
   const result=await api<{invitation_url:string}>(`/customers/${cid}/360/invitations/link`,'POST',{
    contact_id:current.id,current_password:form.get('password'),current_code:form.get('code')
   });
   setLink(result.invitation_url);setConfirm(false);setRevision(v=>v+1);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 const copy=async()=>{
  try{await navigator.clipboard.writeText(link);setMessage(el?'Ο σύνδεσμος αντιγράφηκε.':'Link copied.');}
  catch{setMessage(el?'Επιλέξτε και αντιγράψτε τον σύνδεσμο.':'Select the link and press Ctrl+C to copy.');}
 };
 const send=async()=>{
  if(!current||busy||!customerReady||!contactReady||!deliveryAvailable)return;
  setBusy(true);setError(null);setMessage('');setLink('');setConfirm(false);
  try{
   await api(`/customers/${cid}/360/invitations`,'POST',{contact_id:current.id});
   setMessage(el?'Η πρόσκληση προστέθηκε στην ουρά αποστολής.':'Invitation queued for email delivery.');
   setRevision(v=>v+1);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 const revoke=async(id:string)=>{
  if(busy)return;
  setBusy(true);setError(null);setMessage('');setLink('');setConfirm(false);
  try{
   await api(`/customers/${cid}/360/invitations/${encodeURIComponent(id)}/revoke`,'POST',{});
   setMessage(el?'Η πρόσκληση ακυρώθηκε.':'Invitation revoked.');
   setRevision(v=>v+1);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 return <section className="customer-invite-panel" data-testid="customer-invitations">
  <div className="customer-invite-title"><div><h3><ShieldCheck size={18}/>{el?'Πρόσβαση στην πύλη πελατών':'Customer portal invitations'}</h3><p>{el?'Προσκαλέστε μια υπάρχουσα επαφή να ενεργοποιήσει τον λογαριασμό της. Ο λογαριασμός συνδέεται με τον ίδιο πελάτη, χωρίς δεύτερη εγγραφή.':'Invite an existing contact to set up portal access. Their login links to this customer record without creating a duplicate.'}</p></div><button type="button" className="customer-invite-refresh" data-testid="customer-invite-refresh" disabled={busy} title={el?'Ανανέωση κατάστασης':'Refresh invitation statuses'} aria-label={el?'Ανανέωση κατάστασης':'Refresh invitation statuses'} onClick={()=>{setLink('');setConfirm(false);setMessage('');setRevision(v=>v+1);}}><RefreshCw size={18}/></button></div>
  <InlineError error={error} id="customer-invite-error"/>
  {message&&<p role="status" className="customer-invite-status">{message}</p>}
  {!customerReady&&<p className="customer-invite-warning" role="note" data-testid="customer-invite-customer-ineligible">{customerBlock}</p>}
  {current&&!contactReady&&<p role="note" className="customer-invite-warning" data-testid="customer-invite-contact-permission">{el?'Η επαφή χρειάζεται δικαίωμα «Ανάγνωση πελάτη» πριν σταλεί πρόσκληση. Επεξεργαστείτε τα δικαιώματά της.':'This contact needs Customer read permission before you can invite them. Edit the contact’s portal permissions first.'}</p>}
  {!deliveryAvailable&&<p className="customer-invite-warning">{el?'Για αποστολή email απαιτείται δοκιμασμένο SMTP στις Ρυθμίσεις επικοινωνίας.':'Email delivery requires tested SMTP in communication settings.'}</p>}
  <div className="customer-invite-actions">
   <label>{el?'Υπάρχουσα επαφή':'Existing customer contact'}
    <select data-testid="customer-invite-contact" disabled={busy} value={selected} onChange={e=>{setSelected(e.target.value);setConfirm(false);setLink('');setMessage('');setError(null);}}>
     <option value="">{el?'Επιλέξτε επαφή':'Select contact'}</option>
     {eligible.map(c=><option key={c.id} value={c.id}>{c.name} · {c.email}</option>)}
    </select>
   </label>
   <Button data-testid="customer-invite-send" disabled={!deliveryAvailable||!customerReady||!contactReady||!current||busy} onClick={send}><Mail size={16}/>{busy?(el?'Αποστολή…':'Sending…'):(resend?(el?'Επαναποστολή':'Resend invitation'):(el?'Αποστολή πρόσκλησης':'Send invitation'))}</Button>
   {manual&&!link&&!confirm&&<Button variant="secondary" data-testid="customer-invite-manual" disabled={!customerReady||!current||!contactReady||busy} onClick={()=>setConfirm(true)}>{el?'Δημιουργία συνδέσμου':'Create invitation link'}</Button>}
  </div>
  {current&&<p>{el?'Πρόσβαση επαφής':'Contact permissions'} · {(current.portal_permissions||[]).join(', ')||'—'}</p>}
  {resend&&<p className="customer-invite-warning">{el?'Νέα πρόσκληση ακυρώνει τον προηγούμενο σύνδεσμο.':'A new invitation replaces the previous link.'}</p>}
  {confirm&&current&&manual&&<form className="invite-handoff" onSubmit={createLink}>
   <p>{el?'Επιβεβαιώστε την ταυτότητα του παραλήπτη. Κοινοποιήστε μόνο στον κάτοχο της διεύθυνσης':'Verify the recipient first. This link grants customer access. Share it privately only with'} <strong>{current.email}</strong>.</p>
   <label>{el?'Κωδικός διαχειριστή':'Your password'}<input type="password" name="password" autoComplete="current-password" required/></label>
   <label>{el?'Κωδικός MFA':'Your MFA code'}<input name="code" autoComplete="one-time-code" required/></label>
   <Button type="submit" disabled={busy}>{el?'Δημιουργία συνδέσμου μίας χρήσης':'Generate single-use link'}</Button>
   <Button type="button" disabled={busy} variant="secondary" onClick={()=>setConfirm(false)}>{el?'Ακύρωση':'Cancel'}</Button>
  </form>}
  {link&&<div className="invite-handoff">
   <p>{el?'Ισχύει για 1 ώρα. Η προβολή κλείνει σε 2 λεπτά. Δεν στάλθηκε email.':'Valid for one hour. This view closes in two minutes. No email was sent.'}</p>
   <input aria-label="Invitation link" readOnly value={link} onFocus={e=>e.target.select()}/>
   <Button onClick={copy} data-testid="customer-invite-copy">{el?'Αντιγραφή συνδέσμου':'Copy link'}</Button>
   <Button variant="secondary" onClick={()=>setLink('')}>{el?'Απόκρυψη':'Hide link'}</Button>
  </div>}
  {contacts.length>0&&!eligible.length&&<p role="note">{el?'Η επαφή χρειάζεται email και να μην έχει ήδη συνδεθεί.':'No unlinked contact with an email. Check the existing portal accounts or edit a contact below.'}</p>}
  {!contacts.length&&<div className="customer-invite-empty"><p>{el?'Προσθέστε πρώτα μια επαφή στα Στοιχεία επιχείρησης.':'Add a contact to this customer first, under Business details.'}</p>{onAddContact&&<Button variant="secondary small" data-testid="customer-invite-add-contact" onClick={onAddContact}>{el?'Προσθήκη επαφής':'Add contact'}</Button>}</div>}
  <p className="customer-invite-footnote">{el?'Οι σύνδεσμοι email ισχύουν για 48 ώρες. Οι χειροκίνητοι σύνδεσμοι απαιτούν Super Admin, MFA και HTTPS. Κάθε σύνδεσμος λειτουργεί μία φορά.':'Email links expire in 48 hours. Manual links require a Super Admin with MFA and HTTPS. Each link works once.'}</p>
  {!!invitations.length&&<div className="customer-invite-list">
   <h4>{el?'Ιστορικό προσκλήσεων':'Invitation history'}</h4>
   {invitations.map(invite=><div key={invite.id} className="customer-invite-entry" data-testid="customer-invite-history">
    <div><strong>{invite.email}</strong><span>{invite.delivery_status==='manual'?(el?'Σύνδεσμος · ':'Manual link · '):''}{invite.status==='pending'&&invite.delivery_status==='failed'?(el?'Αποτυχία αποστολής':'Email delivery failed'):invite.status==='pending'&&invite.delivery_status==='queued'?(el?'Σε αναμονή αποστολής':'Awaiting email'):invite.status==='pending'?(el?'Αναμονή ενεργοποίησης':'Awaiting activation'):invite.status==='accepted'?(el?'Ενεργοποιήθηκε':'Activated'):invite.status==='revoked'?(el?'Ακυρώθηκε':'Revoked'):(el?'Έληξε':'Expired')}</span><small>{el?'Λήξη':'Expires'}: {new Date(invite.expires_at).toLocaleString(el?'el-CY':'en-GB')}</small></div>
    {invite.status==='pending'&&<button type="button" disabled={busy} onClick={()=>revoke(invite.id)}>{el?'Ακύρωση':'Revoke'}</button>}
   </div>)}
  </div>}
 </section>;
}
