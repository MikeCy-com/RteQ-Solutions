import React,{useEffect,useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {ArrowUpRight,CheckCircle2,ShieldAlert} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import '../registration-review.css';

type ReviewMatch={id:string;name:string;email:string;account_type:string;
 created_at:string;state:string;record_version:number;email_verified:boolean;
 matched_by_email:boolean;matched_by_vat:boolean};
export default function RegistrationMatchReviews(){
 const {language,user,error}=useApp(),el=language==='el';
 const L=(en:string,gr:string)=>el?gr:en;
 const [params,setParams]=useSearchParams();
 const id=params.get('match')||'';
 const [rows,setRows]=useState<ReviewMatch[]>([]),[total,setTotal]=useState(0),
  [data,setData]=useState<any>(null),[refresh,setRefresh]=useState(0),
  [action,setAction]=useState<'approve'|'reject'>('approve'),
  [target,setTarget]=useState(''),[confirmed,setConfirmed]=useState(false),
  [reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const eligibleTarget=(c:any)=>c.status==='active'&&c.onboarding_state!=='pending'&&
  !['pending','rejected','linked'].includes(c.registration_review_state);
 const allowed=user.roles?.some((r:string)=>['admin','super_admin'].includes(r))&&
  ['customer.read','customer.write','customer.settings.write']
   .every(p=>user.permissions?.includes(p));
 useResourceEffect(()=>{if(!allowed)return;let active=true;
  api('/admin/registration-matches?state=pending')
   .then(r=>{if(active){setRows(r.items||[]);setTotal(r.total||0)}}).catch(error);
  return()=>{active=false};
 },[allowed,refresh]);
 useEffect(()=>{if(!id||!allowed){setData(null);return;}
  let active=true;setData(null);setTarget('');setReason('');setConfirmed(false);
  setAction('approve');
  api('/admin/registration-matches/'+encodeURIComponent(id))
   .then(r=>{if(active)setData(r)}).catch(error);
  return()=>{active=false};
 },[id,refresh,allowed,error]);
 const close=()=>setParams({matches:'1'});
 const submit=async(e:React.FormEvent)=>{e.preventDefault();
  if(!data?.request||busy)return;
  setBusy(true);
  try{
   await api('/admin/registration-matches/'+encodeURIComponent(id)+'/decision','POST',{
    action,target_customer_id:action==='approve'?target:null,
    confirm_identity_verified:action==='approve'&&confirmed,
    reason:reason.trim(),record_version:data.request.record_version
   });
   close();setRefresh(v=>v+1);
  }catch(exc){error(exc)}finally{setBusy(false)}
 };
 if(!allowed)return <p>{L('Not permitted','Δεν έχετε άδεια')}</p>;
 return <main className="rteq-registration-review" data-testid="registration-matches-page">
  <header className="rteq-registration-review-header">
   <div><span className="rteq-review-eyebrow">RTEQ · CUSTOMER MATCH REVIEW</span>
    <h1>{L('Existing customer matches','Αντιστοιχίσεις υπάρχοντων πελατών')}</h1>
    <p>{L('Protect existing CRM records: confirm identity before allowing a new portal login.',
     'Προστασία υφιστάμενων πελατών: επιβεβαιώστε την ταυτότητα πριν εγκρίνετε νέα πρόσβαση.')}</p>
   </div><ShieldAlert size={28}/>
  </header>
  <nav className="rteq-registration-tabs">
   <Link className="btn secondary" to="/workspace/registrations">
    {L('New registrations','Νέες εγγραφές')}</Link>
   <span className="btn" aria-current="page">
    {L('Existing customer matches','Υπάρχοντες πελάτες')}</span>
  </nav>
  <section className="rteq-registration-list">
   <h2>{L('Awaiting identity review','Αναμονή ελέγχου ταυτότητας')}
    <span data-testid="registration-match-count">{total}</span></h2>
   {rows.length?rows.map(row=><button key={row.id} type="button"
    className="rteq-registration-list-row" data-testid={'registration-match-open-'+row.id}
    onClick={()=>setParams({matches:'1',match:row.id})}>
    <span><strong>{row.name}</strong><small>{row.email} ·
     {row.matched_by_email?L(' Email matched',' Αντιστοιχία email'):L(' VAT matched',' Αντιστοιχία ΦΠΑ')}
     {' · '}{row.email_verified?L('Email verified','Email επαληθεύτηκε'):L('Email not verified','Email ανεπιβεβαίωτο')}</small></span>
    <time>{new Date(row.created_at).toLocaleDateString(el?'el-CY':'en-GB')}</time>
    <ArrowUpRight size={16}/>
   </button>):<p className="rteq-registration-empty">
    {L('No existing-customer access requests need review.',
       'Δεν υπάρχουν αιτήσεις για υπάρχοντες πελάτες.')}</p>}
  </section>
  {id&&<div className="rteq-registration-review-shade">
   <section role="dialog" aria-modal="true"
    aria-label={L('Review existing CRM match','Έλεγχος υπάρχοντος πελάτη')}
    className="rteq-registration-detail" data-testid="registration-match-detail">
    <button type="button" className="rteq-registration-close"
     aria-label={L('Close','Κλείσιμο')} onClick={close}>×</button>
    {!data?<p>{L('Loading…','Φόρτωση…')}</p>:<>
     <h2>{data.request?.name}</h2>
     <p className="rteq-registration-meta">{data.request?.email}</p>
     <dl><div><dt>{L('New email verified','Επαληθεύτηκε το νέο email')}</dt>
      <dd>{data.request?.email_verified?L('Yes','Ναι'):L('Not yet','Όχι ακόμη')}</dd></div>
      <div><dt>{L('Match found by','Αντιστοίχιση μέσω')}</dt>
       <dd>{data.request?.matched_by_email?'Email ':''}{data.request?.matched_by_vat?'VAT / VIES':''}</dd></div>
     </dl>
     <form onSubmit={submit} className="rteq-registration-decision">
      <fieldset><legend>{L('Review decision','Απόφαση')}</legend>
       <label><input type="radio" checked={action==='approve'}
        onChange={()=>setAction('approve')}/><CheckCircle2 size={15}/>{L('Approve CRM account access','Έγκριση σύνδεσης')}</label>
       <label><input type="radio" checked={action==='reject'}
        onChange={()=>setAction('reject')}/><ShieldAlert size={15}/>{L('Reject this request','Απόρριψη αίτησης')}</label>
      </fieldset>
      {action==='approve'&&<div className="rteq-registration-link">
       <strong>{L('Select the existing customer profile','Επιλέξτε υπάρχον προφίλ πελάτη')}</strong>
       <div className="rteq-registration-targets">
        {(data.candidates||[]).map((c:any)=><label key={c.id}>
         <input type="radio" name="matched-customer" checked={target===c.id}
          disabled={!eligibleTarget(c)} onChange={()=>setTarget(c.id)}/>
         <span><strong>{c.business_name||c.id}</strong>
          <small>{c.email||'—'} · {c.vat_number||'—'}</small>
          {!eligibleTarget(c)&&<small className="rteq-registration-inactive">
           {L('This customer is inactive or still under review. Resolve its status in CRM before linking.',
              'Ο πελάτης είναι ανενεργός ή σε εκκρεμή έλεγχο. Πρώτα διευθετήστε την κατάσταση στο CRM.')}
          </small>}</span>
         <Link to={'/workspace/customers/'+encodeURIComponent(c.id)}
          target="_blank" onClick={e=>e.stopPropagation()}><ArrowUpRight size={15}/></Link>
        </label>)}
       </div>
       <label className="rteq-registration-attestation">
        <input type="checkbox" checked={confirmed}
         onChange={e=>setConfirmed(e.target.checked)}/>
        {L('I verified that this applicant is authorized by the existing customer. Matching a VAT number alone is not proof of ownership.',
         'Έχω επιβεβαιώσει ότι ο αιτητής έχει εξουσιοδότηση από τον υπάρχοντα πελάτη. Η αντιστοίχιση ΑΦΜ/ΦΠΑ από μόνη της δεν αρκεί.')}
       </label>
      </div>}
      <label htmlFor="registration-match-reason">{L('Decision reason','Αιτιολόγηση')}</label>
      <textarea id="registration-match-reason" data-testid="registration-match-reason"
       required minLength={10} maxLength={1000} rows={3} value={reason}
       onChange={e=>setReason(e.target.value)}/>
      <p className="rteq-registration-warning">
       {L('If approved, a secure first-login email will be queued. No new customer, wallet or order records will be created.',
        'Μετά την έγκριση θα σταλεί πρόσκληση πρώτης σύνδεσης. Δεν δημιουργείται νέος πελάτης ή νέο πορτοφόλι.')}
      </p>
      <button type="submit" className="btn" data-testid="registration-match-submit"
       disabled={busy||(action==='approve'&&(!target||!confirmed||!data.request?.email_verified))}>
       {busy?L('Saving…','Αποθήκευση…'):
        action==='approve'?L('Approve and send password invitation','Έγκριση και πρόσκληση κωδικού'):
         L('Reject request','Απόρριψη αίτησης')}
      </button>
     </form>
    </>}
   </section>
  </div>}
 </main>;
}
