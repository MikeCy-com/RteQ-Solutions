import React,{useState} from 'react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {customerRevisionState} from '../file-order-revision';
import {Button,DateText,Field,FormActions,Modal} from './Elements';

type Props={orderId:string;item:any;language:string;canRequest?:boolean;canReview?:boolean;onChanged:()=>void|Promise<void>};

export default function FileOrderRevisionRequest({orderId,item,language,canRequest=false,canReview=false,onChanged}:Props){
 const{error}=useApp();
 const[mode,setMode]=useState<'request'|'review'|'quote'|null>(null),[reason,setReason]=useState(''),[decision,setDecision]=useState('approve_included'),[amount,setAmount]=useState(''),[quoteReason,setQuoteReason]=useState(''),[busy,setBusy]=useState(false);
 const greek=language==='el';
 const{latest,canRequest:requestAllowed,canReview:reviewAllowed,canQuote:quoteAllowed}=customerRevisionState(item);
 const statusText=(status:string)=>({
  pending:greek?'Σε αναμονή ελέγχου':'Awaiting review',
  approved:greek?'Εγκρίθηκε ως συμπεριλαμβανόμενη':'Approved as included',
  awaiting_quote:greek?'Απαιτείται προσφορά· η εργασία δεν ξεκίνησε':'Quote required; work has not started',
  quote_issued:greek?'Η προσφορά περιμένει απάντηση':'Quote awaiting your response',
  accepted:greek?'Η προσφορά εγκρίθηκε':'Quote accepted',
  declined:greek?'Απορρίφθηκε μετά από έλεγχο':'Declined after review',
  cancelled:greek?'Ακυρώθηκε':'Cancelled',
  completed:greek?'Η αναθεώρηση ολοκληρώθηκε':'Revision completed'
 } as Record<string,string>)[status]||status;
 const respond=async(action:'accept_quote'|'decline_quote')=>{
  if(!latest)return;
  if(action==='accept_quote'&&!window.confirm(greek?`Να αποδεχτείτε ${latest.quote_amount_tokens} tokens και να δεσμευτούν για αυτή την εργασία;`:`Accept ${latest.quote_amount_tokens} tokens and reserve them for this work?`))return;
  setBusy(true);
  try{
   await api(`/file-orders/${orderId}/items/${item.id}/revision-requests/response`,'POST',{
    request_id:latest.id,quote_version:latest.quote_version,action
   });
   await onChanged();toast.success(greek?'Αποθηκεύτηκε':'Saved');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);
  try{
   if(mode==='request')await api(`/file-orders/${orderId}/items/${item.id}/revision-requests`,'POST',{reason});
   else if(mode==='review'&&latest)await api(`/file-orders/${orderId}/items/${item.id}/revision-requests/decision`,'POST',{
    request_id:latest.id,action:decision,reason
   });
   else if(mode==='quote')await api(`/file-orders/${orderId}/items/${item.id}/revision-requests/quote`,'POST',{
    amount_tokens:Number(amount),reason:quoteReason
   });
   setMode(null);setReason('');setAmount('');setQuoteReason('');await onChanged();toast.success(greek?'Αποθηκεύτηκε':'Saved');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <>
  {latest&&<section className="file-order-revision-checklist" data-testid={`customer-revision-request-${item.id}`}>
   <div className="file-order-revision-heading"><strong>{greek?'Αίτημα διόρθωσης πελάτη':'Customer revision request'}</strong><span>{statusText(latest.status)}</span></div>
   <p>{latest.reason}</p>
   {latest.requested_at&&<small><DateText value={latest.requested_at}/></small>}
   {latest.quote_amount_tokens&&<p><strong>{greek?'Προσφορά':'Quote'}: {latest.quote_amount_tokens} tokens</strong>{latest.quote_reason&&<> · {latest.quote_reason}</>}</p>}
   {latest.quote_issued_at&&<small><DateText value={latest.quote_issued_at}/></small>}
   {latest.status==='awaiting_quote'&&<small>{greek?'Δεν ξεκινά πρόσθετη εργασία πριν εκδοθεί και γίνει αποδεκτή η προσφορά.':'No additional work starts until a quote is issued and accepted.'}</small>}
   {latest.status==='accepted'&&<small>{greek?'Τα tokens έχουν δεσμευτεί για αυτή τη διόρθωση. Η εργασία εκκρεμεί.':'Tokens are reserved for this revision. Work is awaiting completion.'}</small>}
   {latest.included===true&&<small>{greek?'Δεν υπάρχει πρόσθετη χρέωση για αυτή τη διόρθωση.':'This revision has no additional charge.'}</small>}
   {canRequest&&latest.status==='quote_issued'&&<div className="tuning-review-actions">
    <Button disabled={busy} data-testid={`accept-revision-quote-${item.id}`} onClick={()=>respond('accept_quote')}>{greek?'Αποδοχή προσφοράς':'Accept quote'}</Button>
    <Button variant="secondary small" disabled={busy} data-testid={`decline-revision-quote-${item.id}`} onClick={()=>respond('decline_quote')}>{greek?'Απόρριψη προσφοράς':'Decline quote'}</Button>
   </div>}
  </section>}
  {canRequest&&requestAllowed&&<Button variant="secondary small" data-testid={`request-customer-revision-${item.id}`} onClick={()=>{setReason('');setMode('request');}}>
   {greek?'Αίτημα διόρθωσης':'Request a revision'}
  </Button>}
  {canReview&&reviewAllowed&&<div className="tuning-review-actions">
   <Button variant="secondary small" data-testid={`review-customer-revision-${item.id}`} onClick={()=>{setDecision('approve_included');setReason('');setMode('review');}}>
    {greek?'Έλεγχος αιτήματος διόρθωσης':'Review revision request'}
   </Button>
  </div>}
  {canReview&&quoteAllowed&&<Button variant="secondary small" data-testid={`issue-revision-quote-${item.id}`} onClick={()=>{setAmount(String(latest?.quote_amount_tokens||''));setQuoteReason(latest?.quote_reason||'');setMode('quote');}}>
   {latest?.status==='quote_issued'?(greek?'Ενημέρωση προσφοράς':'Update quote'):(greek?'Έκδοση προσφοράς':'Issue quote')}
  </Button>}
  <Modal open={!!mode} onClose={()=>setMode(null)} title={mode==='request'?(greek?'Αίτημα διόρθωσης':'Request a revision'):mode==='quote'?(greek?'Προσφορά διόρθωσης':'Revision quote'):(greek?'Έλεγχος αιτήματος πελάτη':'Review customer request')}>
   <form onSubmit={save}>
    {mode==='review'&&<Field label={greek?'Απόφαση':'Decision'}>
     <select data-testid={`customer-revision-decision-${item.id}`} value={decision} onChange={e=>setDecision(e.target.value)}>
      <option value="approve_included">{greek?'Έγκριση ως συμπεριλαμβανόμενη':'Approve as included'}</option>
      <option value="require_quote">{greek?'Απαιτείται προσφορά πριν από την έναρξη εργασιών':'Require a quote before work'}</option>
      <option value="decline">{greek?'Απόρριψη αιτήματος':'Decline request'}</option>
     </select>
    </Field>}
    {mode==='quote'&&<>
     <Field label={greek?'Ποσό προσφοράς σε tokens':'Quote amount in tokens'}>
      <input data-testid={`revision-quote-amount-${item.id}`} type="number" min={1} max={100000} step={1} required value={amount} onChange={e=>setAmount(e.target.value)}/>
     </Field>
     <Field label={greek?'Περιγραφή εργασιών της προσφοράς':'Quoted work details'}>
     <textarea data-testid={`revision-quote-reason-${item.id}`} required minLength={5} maxLength={2000} value={quoteReason} onChange={e=>setQuoteReason(e.target.value)}/>
     </Field>
    </>}
    {mode!=='quote'&&<Field label={mode==='request'?(greek?'Γιατί χρειάζεστε διόρθωση;':'Why do you need a revision?'):(greek?'Αιτιολόγηση ελέγχου':'Review reason')}>
     <textarea data-testid={`customer-revision-reason-${item.id}`} required minLength={5} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/>
    </Field>}
    {mode==='review'&&decision==='require_quote'&&<p className="tuning-review-note">{greek?'Αυτή η ενέργεια δεν χρεώνει τον πελάτη ούτε ξεκινά εργασία. Χρειάζονται προσφορά και αποδοχή από τον πελάτη.':'This does not charge the customer or start work. A quote and customer acceptance are still required.'}</p>}
    <FormActions busy={busy} onClose={()=>setMode(null)}/>
   </form>
  </Modal>
 </>;
}
