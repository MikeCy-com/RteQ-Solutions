import React,{useState} from 'react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {customerRevisionState} from '../file-order-revision';
import {Button,DateText,Field,FormActions,Modal} from './Elements';

type Props={orderId:string;item:any;language:string;canRequest?:boolean;canReview?:boolean;onChanged:()=>void|Promise<void>};

export default function FileOrderRevisionRequest({orderId,item,language,canRequest=false,canReview=false,onChanged}:Props){
 const{error}=useApp();
 const[mode,setMode]=useState<'request'|'review'|null>(null),[reason,setReason]=useState(''),[decision,setDecision]=useState('approve_included'),[busy,setBusy]=useState(false);
 const greek=language==='el';
 const{latest,canRequest:requestAllowed,canReview:reviewAllowed}=customerRevisionState(item);
 const statusText=(status:string)=>({
  pending:greek?'Σε αναμονή ελέγχου':'Awaiting review',
  approved:greek?'Εγκρίθηκε ως συμπεριλαμβανόμενη':'Approved as included',
  awaiting_quote:greek?'Απαιτείται προσφορά· η εργασία δεν ξεκίνησε':'Quote required; work has not started',
  declined:greek?'Απορρίφθηκε μετά από έλεγχο':'Declined after review',
  completed:greek?'Η αναθεώρηση ολοκληρώθηκε':'Revision completed'
 } as Record<string,string>)[status]||status;
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);
  try{
   if(mode==='request')await api(`/file-orders/${orderId}/items/${item.id}/revision-requests`,'POST',{reason});
   else if(mode==='review'&&latest)await api(`/file-orders/${orderId}/items/${item.id}/revision-requests/decision`,'POST',{
    request_id:latest.id,action:decision,reason
   });
   setMode(null);setReason('');await onChanged();toast.success(greek?'נשמר':'Saved');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <>
  {latest&&<section className="file-order-revision-checklist" data-testid={`customer-revision-request-${item.id}`}>
   <div className="file-order-revision-heading"><strong>{greek?'בקשת תיקון לקוח':'Customer revision request'}</strong><span>{statusText(latest.status)}</span></div>
   <p>{latest.reason}</p>
   {latest.requested_at&&<small><DateText value={latest.requested_at}/></small>}
   {latest.status==='awaiting_quote'&&<small>{greek?'לא תתחיל עבודה נוספת עד לקבלת ואישור הצעת מחיר.':'No additional work starts until a quote is issued and accepted.'}</small>}
   {latest.included===true&&<small>{greek?'אין חיוב נוסף עבור תיקון זה.':'This revision has no additional charge.'}</small>}
  </section>}
  {canRequest&&requestAllowed&&<Button variant="secondary small" data-testid={`request-customer-revision-${item.id}`} onClick={()=>{setReason('');setMode('request');}}>
   {greek?'בקשת תיקון':'Request a revision'}
  </Button>}
  {canReview&&reviewAllowed&&<div className="tuning-review-actions">
   <Button variant="secondary small" data-testid={`review-customer-revision-${item.id}`} onClick={()=>{setDecision('approve_included');setReason('');setMode('review');}}>
    {greek?'בדיקת בקשת תיקון':'Review revision request'}
   </Button>
  </div>}
  <Modal open={!!mode} onClose={()=>setMode(null)} title={mode==='request'?(greek?'בקשת תיקון':'Request a revision'):(greek?'בדיקת בקשת לקוח':'Review customer request')}>
   <form onSubmit={save}>
    {mode==='review'&&<Field label={greek?'החלטה':'Decision'}>
     <select data-testid={`customer-revision-decision-${item.id}`} value={decision} onChange={e=>setDecision(e.target.value)}>
      <option value="approve_included">{greek?'אישור כחלק מההזמנה':'Approve as included'}</option>
      <option value="require_quote">{greek?'נדרשת הצעת מחיר לפני העבודה':'Require a quote before work'}</option>
      <option value="decline">{greek?'דחיית הבקשה':'Decline request'}</option>
     </select>
    </Field>}
    <Field label={mode==='request'?(greek?'סיבת בקשת התיקון':'Why do you need a revision?'):(greek?'הערת בדיקה':'Review reason')}>
     <textarea data-testid={`customer-revision-reason-${item.id}`} required minLength={5} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/>
    </Field>
    {mode==='review'&&decision==='require_quote'&&<p className="tuning-review-note">{greek?'הפעולה לא גובה תשלום ולא מתחילה עבודה. הצעת מחיר ואישור לקוח נדרשים בנפרד.':'This does not charge the customer or start work. A quote and customer acceptance are still required.'}</p>}
    <FormActions busy={busy} onClose={()=>setMode(null)}/>
   </form>
  </Modal>
 </>;
}
