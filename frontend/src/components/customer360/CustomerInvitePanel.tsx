import React,{useState} from 'react';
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
 const[deliveryAvailable,setDeliveryAvailable]=useState(false);
 const[selected,setSelected]=useState('');
 const[busy,setBusy]=useState(false);
 const[error,setError]=useState<any>(null);
 const[message,setMessage]=useState('');
 const[revision,setRevision]=useState(0);
 useResourceEffect(()=>{
  let live=true;
  Promise.all([api<Contact[]>(`/customers/${cid}/360/records/contacts`),api<{invitations:Invite[];delivery_available:boolean}>(`/customers/${cid}/360/invitations`)])
   .then(([people,data])=>{if(!live)return;setContacts(people);setInvitations(data.invitations);setDeliveryAvailable(data.delivery_available);})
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
 const send=async()=>{
  if(!current||busy||!customerReady||!contactReady||!deliveryAvailable)return;
  setBusy(true);setError(null);setMessage('');
  try{
   await api(`/customers/${cid}/360/invitations`,'POST',{contact_id:current.id});
   setMessage(el?'Η πρόσκληση προστέθηκε στην ουρά αποστολής.':'Invitation queued for email delivery.');
   setRevision(v=>v+1);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 const revoke=async(id:string)=>{
  if(busy)return;
  setBusy(true);setError(null);setMessage('');
  try{
   await api(`/customers/${cid}/360/invitations/${encodeURIComponent(id)}/revoke`,'POST',{});
   setMessage(el?'Η πρόσκληση ακυρώθηκε.':'Invitation revoked.');
   setRevision(v=>v+1);
  }catch(e){setError(e);}finally{setBusy(false);}
 };
 return <section className="customer-invite-panel" data-testid="customer-invitations">
  <div className="customer-invite-title"><div><h3><ShieldCheck size={18}/>{el?'Πρόσβαση στην πύλη πελατών':'Customer portal invitations'}</h3><p>{el?'Προσκαλέστε μια υπάρχουσα επαφή να ενεργοποιήσει τον λογαριασμό της. Ο λογαριασμός συνδέεται με τον ίδιο πελάτη, χωρίς δεύτερη εγγραφή.':'Invite an existing contact to set up portal access. Their login links to this customer record without creating a duplicate.'}</p></div><button type="button" className="customer-invite-refresh" data-testid="customer-invite-refresh" disabled={busy} title={el?'Ανανέωση κατάστασης':'Refresh invitation statuses'} aria-label={el?'Ανανέωση κατάστασης':'Refresh invitation statuses'} onClick={()=>{setMessage('');setRevision(v=>v+1);}}><RefreshCw size={18}/></button></div>
  <InlineError error={error} id="customer-invite-error"/>
  {message&&<p role="status" className="customer-invite-status">{message}</p>}
  {!customerReady&&<p className="customer-invite-warning" role="note" data-testid="customer-invite-customer-ineligible">{customerBlock}</p>}
  {current&&!contactReady&&<p role="note" className="customer-invite-warning" data-testid="customer-invite-contact-permission">{el?'Η επαφή χρειάζεται δικαίωμα «Ανάγνωση πελάτη» πριν σταλεί πρόσκληση. Επεξεργαστείτε τα δικαιώματά της.':'This contact needs Customer read permission before you can invite them. Edit the contact’s portal permissions first.'}</p>}
  {!deliveryAvailable&&<p className="customer-invite-warning">{el?'Οι προσκλήσεις απαιτούν δοκιμασμένο SMTP στις Ρυθμίσεις επικοινωνίας. Η δημιουργία προσκλήσεων είναι απενεργοποιημένη.':'Invitations require verified managed SMTP in communication settings. Sending is disabled until email delivery is ready.'}</p>}
  <div className="customer-invite-actions">
   <label>{el?'Υπάρχουσα επαφή':'Existing customer contact'}
    <select data-testid="customer-invite-contact" value={selected} onChange={e=>setSelected(e.target.value)}>
     <option value="">{el?'Επιλέξτε επαφή':'Select contact'}</option>
     {eligible.map(c=><option key={c.id} value={c.id}>{c.name} · {c.email}</option>)}
    </select>
   </label>
   <Button data-testid="customer-invite-send" disabled={!deliveryAvailable||!customerReady||!contactReady||!current||busy} onClick={send}><Mail size={16}/>{busy?(el?'Αποστολή…':'Sending…'):(resend?(el?'Επαναποστολή':'Resend invitation'):(el?'Αποστολή πρόσκλησης':'Send invitation'))}</Button>
  </div>
  {!contacts.length&&<div className="customer-invite-empty"><p>{el?'Προσθέστε πρώτα μια επαφή στα Στοιχεία επιχείρησης.':'Add a contact to this customer first, under Business details.'}</p>{onAddContact&&<Button variant="secondary small" data-testid="customer-invite-add-contact" onClick={onAddContact}>{el?'Προσθήκη επαφής':'Add contact'}</Button>}</div>}
  <p className="customer-invite-footnote">{el?'Οι σύνδεσμοι λήγουν σε 48 ώρες, χρησιμοποιούνται μόνο μία φορά και αποστέλλονται στο email της επαφής. Ελέγξτε τα δικαιώματα πρόσβασης της επαφής πριν από την πρόσκληση.':'Links expire after 48 hours and are single-use. They go to the contact email, not staff. Review the contact’s portal permissions before inviting.'}</p>
  {!!invitations.length&&<div className="customer-invite-list">
   <h4>{el?'Ιστορικό προσκλήσεων':'Invitation history'}</h4>
   {invitations.map(invite=><div key={invite.id} className="customer-invite-entry" data-testid="customer-invite-history">
    <div><strong>{invite.email}</strong><span>{invite.status==='pending'&&invite.delivery_status==='failed'?(el?'Αποτυχία αποστολής':'Email delivery failed'):invite.status==='pending'&&invite.delivery_status==='queued'?(el?'Σε αναμονή αποστολής':'Awaiting email'):invite.status==='pending'?(el?'Αναμονή ενεργοποίησης':'Awaiting activation'):invite.status==='accepted'?(el?'Ενεργοποιήθηκε':'Activated'):invite.status==='revoked'?(el?'Ακυρώθηκε':'Revoked'):(el?'Έληξε':'Expired')}</span><small>{el?'Λήξη':'Expires'}: {new Date(invite.expires_at).toLocaleString(el?'el-CY':'en-GB')}</small></div>
    {invite.status==='pending'&&<button type="button" disabled={busy} onClick={()=>revoke(invite.id)}>{el?'Ακύρωση':'Revoke'}</button>}
   </div>)}
  </div>}
 </section>;
}
