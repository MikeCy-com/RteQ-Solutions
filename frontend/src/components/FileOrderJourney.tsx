import React from 'react';
import {CheckCircle2,Clock3,FileDown,FileUp,ShieldCheck} from 'lucide-react';
import {categoryForFileAsset} from '../file-asset-categories';
import './FileOrderJourney.css';

type Props={order:any;language:string;onRefresh:()=>void};
export function originalFileState(order:any){
 const originals=(order?.assets||[]).filter((asset:any)=>asset.role==='input'&&asset.is_deleted!==true&&categoryForFileAsset(asset)==='original');
 if(!originals.length)return 'missing';
 const latest=[...originals].sort((a:any,b:any)=>
  (b.version_no||0)-(a.version_no||0)
  ||String(b.created_at||'').localeCompare(String(a.created_at||''))
  ||String(b.id||'').localeCompare(String(a.id||'')))[0];
 return latest.status==='clean'?'clean':latest.status==='quarantined'?'scanning':'rejected';
}
export function customerCanSubmit(order:any){
 if(order?.status!=='draft')return false;
 const requiresOriginal=(order.items||[]).some((item:any)=>item.requires_file);
 return !requiresOriginal||originalFileState(order)==='clean';
}
export default function FileOrderJourney({order,language,onRefresh}:Props){
 const el=language==='el',original=originalFileState(order);
 const cancelled=order.status==='cancelled';
 const originalNeeded=(order.items||[]).some((item:any)=>item.requires_file);
 const submitted=!['draft','cancelled'].includes(order.status);
 const complete=order.status==='fulfilled';
 const partiallyDelivered=order.status==='partially_fulfilled';
 const steps=[
  {label:el?'Αίτημα':'Request',description:el?'Τα στοιχεία του οχήματος και της υπηρεσίας':'Vehicle and service details',done:true,icon:FileUp},
  {label:el?'Αρχικό αρχείο':'Original file',description:!originalNeeded?(el?'Δεν απαιτείται αρχικό αρχείο':'No original file required'):original==='clean'?(el?'Ελέγχθηκε':'Security check passed'):original==='scanning'?(el?'Έλεγχος ασφαλείας σε εξέλιξη':'Scanning for safety'):original==='rejected'?(el?'Ο έλεγχος απέτυχε — ανεβάστε νέο αρχείο':'File rejected — upload another'):(el?'Ανεβάστε το αρχείο ECU / TCU':'Upload the ECU / TCU read'),done:!originalNeeded||original==='clean',icon:ShieldCheck},
  {label:el?'Υποβολή':'Submit',description:cancelled?(el?'Η παραγγελία ακυρώθηκε':'The order was cancelled'):submitted?(el?'Το αίτημα βρίσκεται στο τμήμα μας':'The team has received your order'):(el?'Επιβεβαίωση & δέσμευση tokens':'Confirm and reserve tokens'),done:submitted,icon:Clock3},
  {label:el?'Παράδοση':'Delivery',description:complete?(el?'Όλες οι υπηρεσίες παραδόθηκαν':'All service items delivered'):partiallyDelivered?(el?'Μερικά αρχεία παραδόθηκαν· τα υπόλοιπα ετοιμάζονται':'Some items delivered; others still in progress'):cancelled?(el?'Δεν υπάρχει ενεργή παράδοση':'No active delivery'):(el?'Επεξεργασία και ανεξάρτητος έλεγχος':'Technician work and independent review'),done:complete,icon:FileDown},
 ];
 return <section className="file-journey" data-testid="file-service-journey" aria-label={el?'Πορεία παραγγελίας':'File order progress'}>
  <div className="file-journey-heading"><div><span>{el?'Η ΠΟΡΕΙΑ ΤΟΥ ΑΡΧΕΙΟΥ ΣΑΣ':'YOUR FILE JOURNEY'}</span><h2>{el?'Από το αρχικό αρχείο στην ασφαλή παράδοση':'From original read to approved delivery'}</h2></div><button type="button" className="file-journey-refresh" onClick={onRefresh}>{el?'Ανανέωση κατάστασης':'Refresh status'}</button></div>
  <ol>{steps.map((step,i)=><li key={i} className={step.done?'is-done':i===1&&original!=='clean'?'is-current':i===2&&order.status==='draft'?'is-current':''}><div className="file-journey-number">{step.done?<CheckCircle2 size={21}/>:<step.icon size={21}/>}</div><div><strong>{step.label}</strong><small>{step.description}</small></div></li>)}</ol>
  {cancelled&&<p className="file-journey-info" role="status">{el?'Η παραγγελία ακυρώθηκε. Τα προηγούμενα αρχεία παραμένουν στο ιστορικό σύμφωνα με την πολιτική διατήρησης.':'This order was cancelled. Existing file history is retained under the retention policy.'}</p>}
  {originalNeeded&&original==='scanning'&&<p className="file-journey-info" role="status">{el?'Το αρχείο έχει μεταφορτωθεί. Ο έλεγχος ασφαλείας μπορεί να χρειαστεί λίγη ώρα· μπορείτε να επιστρέψετε αργότερα.':'Your file was uploaded. Security checks may take time; you can return to this order later.'}</p>}
  {order.status==='draft'&&!customerCanSubmit(order)&&<p className="file-journey-info">{el?'Η υποβολή θα είναι διαθέσιμη αφού εγκριθεί το αρχικό αρχείο από τον έλεγχο ασφαλείας.':'Submission becomes available when your original file passes its security scan.'}</p>}
 </section>;
}
