import React,{useEffect,useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {ArrowUpRight,Check,Link2,Search,ShieldCheck,XCircle} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import '../registration-review.css';
import RegistrationMatchReviews from './RegistrationMatchReviews';

type Registration={id:string;business_name:string;name:string;email:string;
 customer_type:string;created_at:string;record_version:number;
 registration_review_state:string;business_approval_state?:string;
 vat_validation?:{state?:string};country_code?:string};
export default function RegistrationReviews(){
 const{user,language,error}=useApp();const el=language==='el';
 const label=(en:string,gr:string)=>el?gr:en;
 const[params,setParams]=useSearchParams();
 const selectedId=params.get('review')||'';
 const[state,setState]=useState<'pending'|'approved'|'rejected'|'linked'>('pending');
 const[rows,setRows]=useState<Registration[]>([]),[total,setTotal]=useState(0);
 const[detail,setDetail]=useState<any>(null);
 const[decision,setDecision]=useState<'approve'|'reject'|'link'>('approve');
 const[reason,setReason]=useState(''),[search,setSearch]=useState(''),
  [options,setOptions]=useState<any[]>([]),[target,setTarget]=useState(''),
  [confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),
  [revision,setRevision]=useState(0);
 const mayReview=user.roles?.some((r:string)=>['super_admin','admin'].includes(r))&&
  user.permissions?.includes('customer.settings.write')&&
  user.permissions?.includes('customer.write');
 useResourceEffect(()=>{
  if(!mayReview)return;
  let active=true;
  api('/admin/registrations?state='+state).then(d=>{if(active){setRows(d.items||[]);setTotal(d.total||0);}}).catch(error);
  return()=>{active=false};
 },[state,revision,mayReview]);
 useEffect(()=>{
  if(!selectedId||!mayReview){setDetail(null);return;}
  let active=true;
  setDetail(null);setOptions([]);setSearch('');setTarget('');setConfirm(false);setReason('');
  api('/admin/registrations/'+encodeURIComponent(selectedId))
   .then(row=>{if(active)setDetail(row)}).catch(error);
  return()=>{active=false};
 },[selectedId,revision,mayReview,error]);
 useEffect(()=>{
  if(!selectedId||decision!=='link'||search.trim().length<2){setOptions([]);return;}
  let active=true;
  const timer=window.setTimeout(()=>{
   api('/admin/registrations/'+encodeURIComponent(selectedId)+
    '/link-options?q='+encodeURIComponent(search.trim()))
    .then(res=>{if(active)setOptions(res.items||[])})
    .catch(error);
  },250);
  return()=>{active=false;window.clearTimeout(timer)};
 },[search,selectedId,decision,error]);
 const open=(id:string)=>setParams({review:id});
 const close=()=>setParams({});
 const current:Registration|undefined=detail?.registration;
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();
  if(!current||busy)return;
  setBusy(true);
  try{
   await api('/admin/registrations/'+encodeURIComponent(current.id)+'/decision','POST',{
    action:decision,reason:reason.trim(),
    target_customer_id:decision==='link'?target:null,
    confirm_identity_verified:decision==='link'&&confirm,
    record_version:current.record_version
   });
   setRevision(v=>v+1);setDetail(null);close();
  }catch(exc){error(exc)}finally{setBusy(false)}
 };
 if((params.get('matches')==='1'||params.get('match'))&&mayReview)
  return <RegistrationMatchReviews/>;
 if(!mayReview)return <p data-testid="registration-review-denied">{label(
  'You do not have permission to review registrations.',
  'Δεν έχετε άδεια ελέγχου εγγραφών.')}</p>;
 return <main className="rteq-registration-review" data-testid="registration-review-page">
  <header className="rteq-registration-review-header">
   <div><span className="rteq-review-eyebrow">RTEQ · CUSTOMER ADMINISTRATION</span>
    <h1>{label('Registration reviews','Έλεγχος εγγραφών')}</h1>
    <p>{label('Verify new accounts, approve access, or securely link a signup to an existing CRM customer.',
     'Ελέγξτε τις νέες εγγραφές, εγκρίνετε πρόσβαση ή συνδέστε μία εγγραφή με υφιστάμενο πελάτη.')}</p>
   </div><ShieldCheck size={30}/>
  </header>
  <nav className="rteq-registration-tabs">
   <Link className="btn secondary" to="/workspace/registrations?matches=1"
     data-testid="registration-existing-matches-link">
     <Link2 size={15}/>{label('Existing customer matches','Αντιστοιχίσεις υπάρχοντων πελατών')}
   </Link>
  </nav>
  <div className="rteq-registration-tabs">
   {(['pending','approved','linked','rejected'] as const).map(v=>
    <button key={v} type="button" aria-pressed={state===v}
     className={state===v?'active':''} data-testid={'registration-filter-'+v}
     onClick={()=>{setState(v);close();}}>
     {({pending:label('Awaiting review','Αναμονή'),approved:label('Approved','Εγκρίθηκαν'),
       linked:label('Linked','Συνδεδεμένοι'),rejected:label('Rejected','Απορρίφθηκαν')} as any)[v]}
    </button>)}
  </div>
  <section className="rteq-registration-list"><h2>{label('Registrations','Εγγραφές')}
   <span data-testid="registration-review-count">{total}</span></h2>
   {rows.length?rows.map(row=><button key={row.id} type="button" className="rteq-registration-list-row"
    data-testid={'registration-open-'+row.id} onClick={()=>open(row.id)}>
    <span><strong>{row.business_name||row.name}</strong>
     <small>{row.email} · {row.customer_type==='business'?
      label('Business','Επιχείρηση'):label('Individual','Ιδιώτης')}</small></span>
    <time>{new Date(row.created_at).toLocaleDateString(el?'el-CY':'en-GB')}</time>
    <ArrowUpRight size={17}/></button>):
    <p className="rteq-registration-empty">{label('No registrations in this category.',
     'Δεν υπάρχουν εγγραφές σε αυτήν την κατηγορία.')}</p>}
  </section>
  {selectedId&&<div className="rteq-registration-review-shade" role="presentation">
   <section role="dialog" aria-modal="true" aria-label={label('Registration decision','Απόφαση εγγραφής')}
    className="rteq-registration-detail" data-testid="registration-review-detail">
    <button type="button" className="rteq-registration-close" onClick={close} aria-label={label('Close','Κλείσιμο')}>×</button>
    {!detail?<p>{label('Loading registration…','Φόρτωση εγγραφής…')}</p>:<>
     <h2>{current?.business_name||current?.name}</h2>
     <p className="rteq-registration-meta">{current?.email} · {current?.customer_type}</p>
     <dl><div><dt>{label('Email verification','Επαλήθευση email')}</dt>
      <dd>{detail.signup_users?.[0]?.email_verified?label('Verified','Επαληθευμένο'):label('Not verified','Μη επαληθευμένο')}</dd></div>
      <div><dt>{label('VIES status','Κατάσταση VIES')}</dt>
       <dd>{current?.vat_validation?.state||'—'}</dd></div>
      <div><dt>{label('Account approval','Έγκριση λογαριασμού')}</dt>
       <dd>{current?.business_approval_state||'—'}</dd></div>
     </dl>
     <Link to={'/workspace/customers/'+current?.id} className="rteq-registration-profile">
      {label('Open provisional customer profile','Άνοιγμα προσωρινού προφίλ πελάτη')} <ArrowUpRight size={14}/>
     </Link>
     {current?.registration_review_state==='pending'&&<form onSubmit={submit} className="rteq-registration-decision">
      <fieldset><legend>{label('Choose action','Επιλέξτε ενέργεια')}</legend>
       {(['approve','link','reject'] as const).map(v=><label key={v}>
        <input type="radio" checked={decision===v} onChange={()=>setDecision(v)}/>
        {v==='approve'?<><Check size={15}/>{label('Approve','Έγκριση')}</>:
         v==='link'?<><Link2 size={15}/>{label('Link existing customer','Σύνδεση με υπάρχοντα πελάτη')}</>:
         <><XCircle size={15}/>{label('Reject','Απόρριψη')}</>}
       </label>)}</fieldset>
      {decision==='link'&&<div className="rteq-registration-link">
       <label htmlFor="registration-target-search">{label('Search an existing customer by company, email or VAT',
        'Αναζήτηση υπάρχοντος πελάτη με εταιρεία, email ή ΦΠΑ')}</label>
       <div className="rteq-registration-search"><Search size={16}/>
        <input id="registration-target-search" data-testid="registration-link-search"
         value={search} onChange={e=>setSearch(e.target.value)} placeholder={label('Search existing customers…','Αναζήτηση πελατών…')}/>
       </div>
       <div className="rteq-registration-targets">{options.map(option=>
        <label key={option.id}><input type="radio" name="target-customer" checked={target===option.id}
         onChange={()=>setTarget(option.id)}/>
         <span><strong>{option.business_name}</strong><small>{option.email||option.vat_number}</small></span></label>)}</div>
       <label className="rteq-registration-attestation">
        <input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/>
        {label('I verified that this person is authorised to access the selected customer account. The financial records and wallet will not be merged.',
         'Έχω επιβεβαιώσει ότι ο χρήστης δικαιούται πρόσβαση στον επιλεγμένο πελάτη. Τα οικονομικά στοιχεία και το πορτοφόλι δεν συγχωνεύονται.')}
       </label>
      </div>}
      <label htmlFor="registration-reason">{label('Reason for decision (required)','Αιτιολόγηση απόφασης (υποχρεωτική)')}</label>
      <textarea id="registration-reason" data-testid="registration-decision-reason" minLength={10} maxLength={1000}
       required rows={3} value={reason} onChange={e=>setReason(e.target.value)}/>
      <p className="rteq-registration-warning">{decision==='link'?label(
       'Linking requires a transaction-capable database and a verified email. The signup must have no existing financial activity.',
       'Η σύνδεση απαιτεί επαληθευμένο email, συναλλαγές βάσης δεδομένων και χωρίς προηγούμενη οικονομική δραστηριότητα.'):
       label('Business approval also requires current verified VIES evidence and an approved email.',
        'Η έγκριση επιχείρησης απαιτεί έγκυρη επαλήθευση VIES και email.')}</p>
      <button className="btn" type="submit" disabled={busy||(decision==='link'&&(!target||!confirm))||
       (decision!=='reject'&&!detail.signup_users?.[0]?.email_verified)}
       data-testid="registration-submit-decision">
       {busy?label('Saving…','Αποθήκευση…'):
        decision==='approve'?label('Approve registration','Έγκριση εγγραφής'):
        decision==='reject'?label('Reject registration','Απόρριψη εγγραφής'):
        label('Connect to existing profile','Σύνδεση με υπάρχον προφίλ')}
      </button>
     </form>}
    </>}
   </section>
  </div>}
 </main>;
}
