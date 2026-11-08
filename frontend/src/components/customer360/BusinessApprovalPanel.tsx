import React,{useState} from 'react';
import {api} from '../../api';
import {useApp} from '../../context';
import {Button,Field} from '../Elements';

/** Audited account-type decisions, separate from editing CRM contact details. */
export default function BusinessApprovalPanel({customer,onSaved}:{customer:any;onSaved:()=>void}){
 const {language,error}=useApp();
 const text=(en:string,el:string)=>language==='el'?el:en;
 const [action,setAction]=useState('convert');
 const [reason,setReason]=useState('');
 const [name,setName]=useState(customer.business_name||'');
 const [country,setCountry]=useState(customer.country_code||'CY');
 const [vat,setVat]=useState(customer.vat_number||'');
 const [confirmed,setConfirmed]=useState(false);
 const [busy,setBusy]=useState(false);
 const isBusiness=customer.customer_type==='business';
 const state=customer.business_approval_state||(isBusiness?'unreviewed':'not_required');
 const actions=isBusiness?[
  ['approve',text('Approve business','Έγκριση επιχείρησης')],
  ['reject',text('Reject / suspend business access','Απόρριψη επαγγελματικής πρόσβασης')],
  ['individual',text('Convert to personal account','Μετατροπή σε προσωπικό λογαριασμό')]
 ]:[['convert',text('Convert to business','Μετατροπή σε επιχείρηση')]];
 const currentAction=actions.some(x=>x[0]===action)?action:actions[0][0];
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();if(!confirmed||busy)return;
  setBusy(true);
  try{await api(`/crm/customers/${customer.id}/business-approval`,'POST',{
   action:currentAction,reason,business_name:currentAction==='convert'?name:'',
   country_code:currentAction==='convert'?country:'',
   vat_number:currentAction==='convert'?vat:''
  });setReason('');setConfirmed(false);onSaved();}
  catch(e){error(e);}finally{setBusy(false);}
 };
 return <section className="detail-section" data-testid="crm-business-approval">
  <h3>{text('Business account approval','Έγκριση επαγγελματικού λογαριασμού')}</h3>
  <p>{text('Account type','Τύπος λογαριασμού')}: <strong>{isBusiness?text('Business','Επιχείρηση'):text('Individual','Ιδιώτης')}</strong> · {text('Approval state','Κατάσταση έγκρισης')}: <strong data-testid="business-approval-state">{state}</strong></p>
  <p>{text('VIES evidence','Έλεγχος VIES')}: {customer.vat_validation?.state||text('Unverified','Μη επαληθευμένο')}. {text('Approval requires a valid server-side VIES check and a verified customer email.','Για την έγκριση απαιτούνται έγκυρος έλεγχος VIES και επαληθευμένο email.')}</p>
  <form className="account-details-form" onSubmit={save}>
   <Field label={text('Account action','Ενέργεια λογαριασμού')}><select value={currentAction} data-testid="business-approval-action" onChange={e=>{setAction(e.target.value);setConfirmed(false);}}>{actions.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field>
   {currentAction==='convert'&&<div className="form-grid">
    <Field label={text('Company name','Επωνυμία εταιρείας')}><input value={name} required minLength={2} maxLength={180} onChange={e=>setName(e.target.value)}/></Field>
    <Field label={text('VAT country','Χώρα ΦΠΑ')}><input value={country} required minLength={2} maxLength={2} onChange={e=>setCountry(e.target.value.toUpperCase())}/></Field>
    <Field label={text('VAT number','Αριθμός ΦΠΑ / ΑΦΜ')}><input value={vat} required maxLength={40} onChange={e=>setVat(e.target.value)}/></Field>
   </div>}
   <Field label={text('Reason (required for audit)','Αιτιολογία (υποχρεωτική για έλεγχο)')}><textarea value={reason} data-testid="business-approval-reason" required minLength={8} maxLength={1000} onChange={e=>setReason(e.target.value)} rows={2}/></Field>
   <label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>{text('I confirm this account decision','Επιβεβαιώνω την ενέργεια στον λογαριασμό')}</label>
   <Button data-testid="business-approval-submit" disabled={!confirmed||reason.trim().length<8||busy}>{busy?text('Saving…','Αποθήκευση…'):text('Apply account decision','Εφαρμογή ενέργειας')}</Button>
  </form>
 </section>;
}
