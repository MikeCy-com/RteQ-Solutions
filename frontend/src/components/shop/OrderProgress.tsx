import React from 'react';
import {DateText} from '../Elements';
import './order-progress.css';

const states:Record<string,[string,string]>={
 payment:['Awaiting payment','Αναμονή πληρωμής'],
 unpaid:['Payment incomplete','Η πληρωμή δεν ολοκληρώθηκε'],
 pending:['Awaiting activation','Αναμονή ενεργοποίησης'],
 partial:['Partially activated','Μερική ενεργοποίηση'],
 complete:['Activation complete','Ολοκληρώθηκε η ενεργοποίηση'],
 refund:['Refund recorded','Καταγράφηκε επιστροφή χρημάτων'],
 issued:['Activated','Ενεργοποιήθηκε'],
 renewed:['Renewed','Ανανεώθηκε'],
 corrected:['Coverage adjusted after refund','Η κάλυψη προσαρμόστηκε μετά την επιστροφή']
};

export function OrderProgress({order,language,detail=false}:{order:any;language:string;detail?:boolean}){
 const progress=order.licence_progress;
 if(!progress?.entries?.length)return null;
 const el=language==='el';
 const label=(state:string)=>states[state]?.[el?1:0]||'—';
 const review=order.licence_review_required;
 if(!detail)return <small className="order-activation-summary" data-testid={'activation-'+order.id}>
  {el?'Άδειες':'Licences'} · {label(progress.state)}
  {review&&<strong> · {el?'Χρειάζεται έλεγχος':'Review required'}</strong>}
 </small>;
 return <section className="order-activation" data-testid="order-activation">
  <h3>{el?'Ενεργοποίηση αδειών':'Licence activation'}</h3>
  <ul>{progress.entries.map((entry:any,index:number)=><li key={index}>
   <strong>{entry.name}</strong>
   <span>{entry.device?(el?'Συσκευή':'Device licence'):(el?'Λογαριασμός':'Account licence')}</span>
   <span>{label(entry.state)}{entry.at&&<> · <DateText value={entry.at}/></>}</span>
   {entry.ends_at&&<small>{el?'Λήξη κατά την έκδοση':'Expiry at issue'} · <DateText value={entry.ends_at}/></small>}
  </li>)}</ul>
  {['complete','partial','refund'].includes(progress.state)&&<p>
   {el?'Εδώ εμφανίζεται το ιστορικό παραγγελίας. Για την τρέχουσα κάλυψη δείτε τις άδειες του λογαριασμού σας.':'This is your order history. Check your account licences for current coverage.'}
  </p>}
 </section>;
}

export function ActivationFilter({value,language,onChange}:{value:string;language:string;onChange:(value:string)=>void}){
 const el=language==='el';
 return <select data-testid="shop-activation-filter" aria-label={el?'Ενεργοποίηση άδειας':'Licence activation'} value={value}
  onChange={event=>onChange(event.target.value)}>
  <option value="">{el?'Όλες οι παραγγελίες':'All orders'}</option>
  <option value="pending">{el?'Πληρωμένες · Εκκρεμεί ενεργοποίηση':'Paid · Activation outstanding'}</option>
  <option value="review">{el?'Πληρωμένες · Έλεγχος ενεργοποίησης':'Paid · Activation review required'}</option>
  <option value="complete">{el?'Πληρωμένες · Ενεργοποίηση ολοκληρώθηκε':'Paid · Activation complete'}</option>
 </select>;
}
