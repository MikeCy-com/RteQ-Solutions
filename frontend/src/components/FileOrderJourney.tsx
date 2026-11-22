import React from 'react';
import {CheckCircle2,Clock3,FileDown,FileUp,ShieldCheck} from 'lucide-react';
import {categoryForFileAsset} from '../file-asset-categories';
import './FileOrderJourney.css';

type Props={order:any;language:string;onRefresh:()=>void};
export function originalFileState(order:any){
 const originals=(order?.assets||[]).filter((asset:any)=>asset.role==='input'&&categoryForFileAsset(asset)==='original');
 if(originals.some((asset:any)=>asset.status==='clean'))return 'clean';
 if(originals.some((asset:any)=>asset.status==='quarantined'))return 'scanning';
 if(originals.some((asset:any)=>asset.status==='rejected'))return 'rejected';
 return 'missing';
}
export function customerCanSubmit(order:any){
 if(order?.status!=='draft')return false;
 const requiresOriginal=(order.items||[]).some((item:any)=>item.requires_file);
 return !requiresOriginal||originalFileState(order)==='clean';
}
export default function FileOrderJourney({order,language,onRefresh}:Props){
 const el=language==='el',original=originalFileState(order);
 const submitted=order.status!=='draft';
 const complete=['fulfilled','partially_fulfilled'].includes(order.status);
 const steps=[
  {label:el?'Αίτημα':'Request',description:el?'Τα στοιχεία του οχήματος και της υπηρεσίας':'Vehicle and service details',done:true,icon:FileUp},
  {label:el?'Αρχικό αρχείο':'Original file',description:original==='clean'?(el?'Ελέγχθηκε':'Security check passed'):original==='scanning'?(el?'Έλεγχος ασφαλείας σε εξέλιξη':'Scanning for safety'):original==='rejected'?(el?'Ο έλεγχος απέτυχε — ανεβάστε νέο αρχείο':'File rejected — upload another'):(el?'Ανεβάστε το αρχείο ECU / TCU':'Upload the ECU / TCU read'),done:original==='clean',icon:ShieldCheck},
  {label:el?'Υποβολή':'Submit',description:submitted?(el?'Το αίτημα βρίσκεται στο τμήμα μας':'The team has received your order'):(el?'Επιβεβαίωση & δέσμευση tokens':'Confirm and reserve tokens'),done:submitted,icon:Clock3},
  {label:el?'Παράδοση':'Delivery',description:complete?(el?'Το εγκεκριμένο αρχείο είναι διαθέσιμο':'Approved file available to download'):(el?'Έλεγχος και επεξεργασία από τον τεχνικό':'Technician work and independent review'),done:complete,icon:FileDown},
 ];
 return <section className="file-journey" data-testid="file-service-journey" aria-label={el?'Πορεία παραγγελίας':'File order progress'}>
  <div className="file-journey-heading"><div><span>{el?'Η ΠΟΡΕΙΑ ΤΟΥ ΑΡΧΕΙΟΥ ΣΑΣ':'YOUR FILE JOURNEY'}</span><h2>{el?'Από το αρχικό αρχείο στην ασφαλή παράδοση':'From original read to approved delivery'}</h2></div><button type="button" className="file-journey-refresh" onClick={onRefresh}>{el?'Ανανέωση κατάστασης':'Refresh status'}</button></div>
  <ol>{steps.map((step,i)=><li key={i} className={step.done?'is-done':i===1&&original!=='clean'?'is-current':i===2&&order.status==='draft'?'is-current':''}><div className="file-journey-number">{step.done?<CheckCircle2 size={21}/>:<step.icon size={21}/>}</div><div><strong>{step.label}</strong><small>{step.description}</small></div></li>)}</ol>
  {original==='scanning'&&<p className="file-journey-info" role="status">{el?'Το αρχείο έχει μεταφορτωθεί. Ο έλεγχος ασφαλείας μπορεί να χρειαστεί λίγη ώρα· μπορείτε να επιστρέψετε αργότερα.':'Your file was uploaded. Security checks may take time; you can return to this order later.'}</p>}
  {order.status==='draft'&&!customerCanSubmit(order)&&<p className="file-journey-info">{el?'Η υποβολή θα είναι διαθέσιμη αφού εγκριθεί το αρχικό αρχείο από τον έλεγχο ασφαλείας.':'Submission becomes available when your original file passes its security scan.'}</p>}
 </section>;
}
