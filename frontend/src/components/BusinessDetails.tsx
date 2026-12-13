import React,{useState} from 'react';
import {Building2,CheckCircle2} from 'lucide-react';
import {toast} from 'sonner';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Badge,Notice} from './Elements';
import '../portal-commerce.css';

export default function BusinessDetails(){
 const {user,language,error}=useApp();
 const L=(a:string,b:string)=>language==='el'?b:a;
 const [data,setData]=useState<any>(),[choice,choose]=useState(''),[retry,reload]=useState(0),[failed,fail]=useState(false);
 useResourceEffect(()=>{
  let live=true;fail(false);
  api('/profile/business').then(d=>{if(live)setData(d);}).catch(()=>{if(live)fail(true);});
  return()=>{live=false;};
 },[user.id,retry]);
 if(failed)return <Button onClick={()=>reload(v=>v+1)}>{L('Retry business details','Νέα προσπάθεια')}</Button>;
 if(!data)return <p role="status">{L('Loading accounts…','Φόρτωση…')}</p>;
 const rows=data.accounts||[],account=rows.find((r:any)=>r.id===choice)||(rows.length===1?rows[0]:null);
 if(!rows.length)return <Notice>{L('No linked customer account. Contact RteQ for help.','Δεν υπάρχει συνδεδεμένος λογαριασμός. Επικοινωνήστε με τη RteQ.')}</Notice>;
 return <section className="rq-panel" data-testid="business-details">
  <h2><Building2 size={21}/>{L('Business details','Στοιχεία επιχείρησης')}</h2>
  {rows.length>1&&<Field label={L('Customer account','Λογαριασμός πελάτη')}><select value={choice} onChange={e=>choose(e.target.value)}>
   <option value="">{L('Choose an account','Επιλέξτε λογαριασμό')}</option>
   {rows.map((r:any)=><option key={r.id} value={r.id}>{r.name} · {r.id.slice(-6)}</option>)}
  </select></Field>}
  {account&&(account.state==='approved'?<>
   <h3><CheckCircle2 size={18}/> {account.business_name} · {L('Approved','Εγκεκριμένη')}</h3>
   <dl className="rq-fields">{[[L('Legal name','Επωνυμία'),account.legal_name||account.business_name],
    [L('VAT number','ΑΦΜ'),account.vat_number],[L('Country','Χώρα'),account.country_code],
    [L('Business address','Έδρα'),[account.address,account.city,account.postal_code].filter(v=>typeof v==='string').join(', ')],
    [L('VAT verification','Έλεγχος ΑΦΜ'),account.verification]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value||'—'}</dd></div>)}</dl>
    <Link className="text-link" to="/portal/assistant">{L('Request a correction','Ζητήστε διόρθωση')}</Link>
   </>:<Application key={account.id+account.state} row={account} countries={data.countries} refresh={()=>{setData(null);reload(x=>x+1);}} onError={error}/>)}
 </section>;
}

function Application({row,countries,refresh,onError}:any){
 const {language,user}=useApp(),L=(a:string,b:string)=>language==='el'?b:a;
 const [name,setName]=useState(row.business_name||''),[country,setCountry]=useState(countries.includes(row.country_code)?row.country_code:'CY');
 const [vat,setVat]=useState(row.vat_number||''),[busy,setBusy]=useState(false);
 const pending=row.state==='pending';
 return <>
  {pending&&<Notice>{L('Awaiting admin review','Αναμονή ελέγχου')} · {row.business_name} {row.vat_number}</Notice>}
  {row.state==='rejected'&&<Notice>{L('The request was declined. Check the details before resubmitting.','Η αίτηση απορρίφθηκε. Ελέγξτε τα στοιχεία και υποβάλετε ξανά.')}</Notice>}
  {row.can_apply?<form className="rq-form" onSubmit={async e=>{
   e.preventDefault();if(busy)return;setBusy(true);
   try{await api('/profile/business/'+encodeURIComponent(row.id),'POST',{business_name:name.trim(),country_code:country,vat_number:vat.trim()});
    toast.success(L('Sent for admin review','Στάλθηκε για έγκριση'));refresh();
   }catch(err){onError(err);setBusy(false);}
  }}>
   <p>{L('Submit your registered company and VAT number for review. Your personal details stay separate.','Υποβάλετε την επωνυμία και τον ΑΦΜ σας για έλεγχο. Τα προσωπικά στοιχεία παραμένουν ξεχωριστά.')}</p>
   <div className="rq-fields">
    <Field label={L('Registered business name','Επωνυμία επιχείρησης')}><input required minLength={2} maxLength={180} autoComplete="organization" value={name} onChange={e=>setName(e.target.value)}/></Field>
    <Field label={L('VAT country (VIES)','Χώρα ΦΠΑ (VIES)')}><select required value={country} onChange={e=>setCountry(e.target.value)}>
     {countries.map((code:string)=><option key={code} value={code}>{code}</option>)}</select></Field>
    <Field label={L('VAT number','ΑΦΜ')}><input required maxLength={40} minLength={2} value={vat} onChange={e=>setVat(e.target.value)}/></Field>
   </div>
   {!user.email_verified&&<p>{L('Verify your email in Sign-in and security before approval.','Επαληθεύστε το email σας πριν την έγκριση.')}</p>}
   <Button type="submit" disabled={busy||name.trim().length<2||vat.trim().length<2}>{L('Send for approval','Αποστολή για έγκριση')}</Button>
  </form>:!pending&&<Notice>{L('Contact RteQ to request business access.','Επικοινωνήστε με τη RteQ για πρόσβαση.')}</Notice>}
 </>;
}

export function BusinessQueue({changed}:{changed:()=>void}){
 const {language,error}=useApp(),L=(a:string,b:string)=>language==='el'?b:a;
 const [rows,setRows]=useState<any[]>([]),[busy,setBusy]=useState(false),[retry,reload]=useState(0),[failed,fail]=useState(false);
 useResourceEffect(()=>{let active=true;fail(false);api('/crm/business-applications').then(d=>{if(active)setRows(d);}).catch(()=>{if(active)fail(true);});return()=>{active=false;};},[retry]);
 if(failed)return <Button onClick={()=>reload(n=>n+1)}>{L('Retry business applications','Επανάληψη αιτήσεων')}</Button>;
 if(!rows.length)return null;
 return <details className="rq-panel" data-testid="business-queue"><summary>{L('Business applications','Αιτήσεις επιχειρήσεων')} · {rows.length}</summary>
  {rows.map(r=><form className="rq-form" key={r.id} onSubmit={async e=>{
   e.preventDefault();if(busy)return;const data=new FormData(e.currentTarget);setBusy(true);
   try{await api('/crm/business-applications/'+encodeURIComponent(r.customer_id),'POST',{
    application_id:r.id,action:data.get('action'),reason:data.get('reason')});
    toast.success(L('Review saved','Η απόφαση αποθηκεύτηκε'));reload(n=>n+1);changed();
   }catch(err){error(err);}finally{setBusy(false);}
  }}>
   <div><Link className="text-link" to={'/workspace/customers/'+encodeURIComponent(r.customer_id)}>{r.customer_name||r.customer_id}</Link>
    <p>{L('Applicant','Αιτών')} · {r.applicant?.name} · {r.applicant?.email} · {r.applicant?.email_verified?L('Verified email','Επαληθευμένο email'):L('Email verification required','Απαιτείται επαλήθευση email')}</p>
    <h3>{r.business_name}</h3>{r.country_code} · {r.vat_number} · {r.submitted_at.slice(0,10)} <Badge value="pending"/></div>
   <div className="rq-fields">
    <Field label={L('Decision','Απόφαση')}><select name="action" defaultValue="" required><option value="">{L('Select','Επιλέξτε')}</option>
     <option value="approve">{L('Verify VAT and approve','Έλεγχος ΑΦΜ και έγκριση')}</option><option value="reject">{L('Reject','Απόρριψη')}</option>
    </select></Field>
    <Field label={L('Internal review note','Εσωτερική σημείωση')}><input name="reason" required minLength={8} maxLength={500}/></Field>
   </div><Button type="submit" disabled={busy}>{L('Save decision','Αποθήκευση απόφασης')}</Button>
  </form>)}
 </details>;
}
