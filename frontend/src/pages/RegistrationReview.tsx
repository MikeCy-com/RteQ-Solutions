import React,{useState} from 'react';
import {Link,useParams} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button} from '../components/Elements';
import {InlineError} from '../components/InlineError';

export default function RegistrationReview(){
 const{user,language}=useApp();const el=language==='el';
 const {id}=useParams();const[queue,setQueue]=useState<any>(null),[detail,setDetail]=useState<any>(null),[contacts,setContacts]=useState<any[]>([]);
 const[cid,setCid]=useState(''),[contact,setContact]=useState(''),[confirmed,setConfirmed]=useState(false),[reason,setReason]=useState('');
 const[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null),[revision,setRevision]=useState(0);
 const allowed=Boolean(user?.roles?.some((r:string)=>['admin','super_admin'].includes(r))&&['customer.read','customer.write','customer.settings.write'].every(p=>user?.permissions?.includes(p)));
 useResourceEffect(()=>{if(!allowed)return;let live=true;setDetail(null);setQueue(null);setCid('');setContact('');setConfirmed(false);setReason('');setFailure(null);
  api(id?'/customer-registration-requests/'+encodeURIComponent(id):'/customer-registration-requests').then(x=>{if(live){if(id)setDetail(x);else setQueue(x);}}).catch(e=>{if(live)setFailure(e);});
  return()=>{live=false;};},[id,revision,allowed]);
 useResourceEffect(()=>{setContacts([]);setContact('');setConfirmed(false);if(!allowed||!cid)return;let live=true;
  api('/customers/'+encodeURIComponent(cid)+'/360/records/contacts').then(x=>{if(live)setContacts(x);}).catch(e=>{if(live)setFailure(e);});
  return()=>{live=false;};},[cid,allowed]);
 if(!allowed)return <p>{el?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</p>;
 const r=detail?.request;
 const eligible=contacts.filter(c=>String(c.email||'').trim().toLowerCase()===r?.email&&!c.portal_user_id&&c.portal_permissions?.includes('customer.read'));
 const decision=async(action:'invite'|'reject'|'reopen')=>{
  if(busy||!id)return;
  if(action==='invite'&&(!confirmed||!cid||!eligible.some(c=>c.id===contact)))return;
  setBusy(true);setFailure(null);
  try{
   if(action==='invite')await api('/customers/'+encodeURIComponent(cid)+'/360/invitations','POST',{contact_id:contact,registration_request_id:id});
   else if(action==='reject')await api('/customer-registration-requests/'+encodeURIComponent(id)+'/reject','POST',{reason});
   else await api('/customer-registration-requests/'+encodeURIComponent(id)+'/reopen','POST',{});
   setRevision(v=>v+1);
  }catch(e){setFailure(e);}finally{setBusy(false);}
 };
 return <><PageHeading title={el?'Αιτήσεις εγγραφής':'Registration requests'} subtitle={el?'Έλεγχος πριν από την ενεργοποίηση':'Review before activating customer access'}/>
 <InlineError error={failure} id="registration-review-error"/>
 {id&&<Link to="/workspace/registrations">{el?'Όλες οι αιτήσεις':'All requests'}</Link>}
 {!id&&queue&&<section className="workspace-section"><h2>{queue.pending_count} {el?'σε αναμονή':'pending'}</h2>{queue.items.map((row:any)=><p key={row.id}><Link to={'/workspace/registrations/'+encodeURIComponent(row.id)}>{row.name} · {row.email}</Link> · {row.status}</p>)}</section>}
 {r&&<section className="workspace-section"><h2>{r.name}</h2><p>{r.email} · {r.account_type} · {r.status}</p>{r.business_name&&<p>{r.business_name} · {r.vat_number}</p>}
 {detail.existing_login&&<p role="note">{el?'Υπάρχει ήδη λογαριασμός με αυτό το email. Ελέγξτε πριν συνδέσετε.':'An existing login uses this email. Review before linking.'} {detail.existing_login_status}</p>}
 {detail.restricted_login&&<p role="alert">{el?'Προστατευμένος λογαριασμός: απαιτείται ειδικός έλεγχος.':'Protected identity: manual security review required.'}</p>}
 {r.status==='pending'&&<><h3>{el?'Πιθανές αντιστοιχίσεις':'Possible customer matches'}</h3>
 {detail.matches_truncated&&<p role="alert">{el?'Πολλαπλές αντιστοιχίσεις — απαιτείται έλεγχος CRM.':'Too many matches — resolve in CRM before approval.'}</p>}
 {!detail.matches.length&&<p>{el?'Δεν βρέθηκε ακριβής αντιστοίχιση. Ελέγξτε το CRM και δημιουργήστε πελάτη μόνο αν χρειάζεται.':'No exact match. Review CRM and create a customer only if necessary.'} <Link to="/workspace/customers">{el?'Πελάτες':'Customers'}</Link></p>}
 {detail.matches.map((m:any)=><p key={m.id}><Link to={'/workspace/customers/'+encodeURIComponent(m.id)}>{m.business_name||m.name} · {m.email}</Link> · {m.status}</p>)}
 <label>{el?'Επιλογή πελάτη':'Select reviewed customer'}<select value={cid} onChange={e=>setCid(e.target.value)}><option value="">—</option>{detail.matches.filter((m:any)=>m.status==='active'&&m.customer_type===r.account_type).map((m:any)=><option key={m.id} value={m.id}>{m.business_name||m.name} · {m.email}</option>)}</select></label>
 {cid&&<><p>{el?'Για ηλεκτρονική αγορά η επαφή χρειάζεται δικαιώματα ανάγνωσης και εγγραφής στα οικονομικά. Η έγκριση επιχείρησης δεν τα εκχωρεί.':'For online checkout the contact needs finance.read and finance.write. Business approval leaves these permissions unchanged.'}</p><label>{el?'Επαφή με το ίδιο email':'Contact with matching email'}<select value={contact} onChange={e=>{setContact(e.target.value);setConfirmed(false);}}><option value="">—</option>{eligible.map(c=><option key={c.id} value={c.id}>{c.name} · {c.email}</option>)}</select></label>{!eligible.length&&<p>{el?'Ελέγξτε την επαφή και τα δικαιώματα στο προφίλ πελάτη.':'Check the contact and portal permissions on the customer profile.'}</p>}
 <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>{el?'Επιβεβαιώνω την ταυτότητα, την αντιστοίχιση και τα δικαιώματα.':'I have independently checked identity, customer match and permissions.'}</label></>}
 <Button disabled={busy||!confirmed||!contact||detail.restricted_login||detail.matches_truncated} onClick={()=>decision('invite')}>{el?'Έγκριση και αποστολή πρόσκλησης':'Approve and queue activation invitation'}</Button>
 <hr/><label>{el?'Αιτία απόρριψης':'Rejection reason'}<input value={reason} maxLength={300} onChange={e=>setReason(e.target.value)}/></label><Button variant="secondary" disabled={busy||reason.trim().length<3} onClick={()=>decision('reject')}>{el?'Απόρριψη':'Reject'}</Button></>}
 {r.status==='invited'&&<p>{el?'Η πρόσκληση έχει δημιουργηθεί.':'Activation invitation created.'} {r.customer_id&&<Link to={'/workspace/customers/'+encodeURIComponent(r.customer_id)}>{el?'Προφίλ πελάτη':'Customer profile'}</Link>} {detail.invitation_status} · {detail.delivery_status} {detail.invitation_status==='expired'&&<Button variant="secondary" disabled={busy} onClick={()=>decision('reopen')}>{el?'Επανέλεγχος':'Reopen for review'}</Button>}</p>}
 </section>}</>;
}
