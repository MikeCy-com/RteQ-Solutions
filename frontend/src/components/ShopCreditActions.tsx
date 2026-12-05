import React,{useState} from 'react';
import {api,download} from '../api';
import {Button,Field,Modal,Notice} from './Elements';

export default function ShopCreditActions({note,user,language,error,onChanged}:{note:any;user:any;language:string;error:(e:any)=>void;onChanged:()=>Promise<unknown>}){
 const t=(en:string,el:string)=>language==='el'?el:en;
 const [detail,setDetail]=useState<any>(null),[amounts,setAmounts]=useState<{net:string;tax:string}[]>([]),[evidence,setEvidence]=useState(''),[busy,setBusy]=useState(false),[issue,setIssue]=useState(false);
 const path='/finance/accounting/credit-notes/'+encodeURIComponent(note.id);
 const money=(minor:number)=>(minor/100).toFixed(2)+' '+note.currency;
 const canApprove=user.permissions.includes('finance.approve');
 const open=async()=>{setBusy(true);try{const d=await api(path+'/shop-review');setDetail(d);setAmounts(d.lines.map((_:any,i:number)=>{const prev=d.reviewed_lines.find((x:any)=>x.invoice_line_index===i);return {net:String(prev?.subtotal_minor??0),tax:String(prev?.tax_minor??0)};}));setEvidence('');}catch(e){error(e);}finally{setBusy(false);}};
 const valid=amounts.every(x=>[x.net,x.tax].every(v=>/^\d+$/.test(v)&&Number.isSafeInteger(Number(v))&&Number(v)<=10000000000));
 const sum=amounts.reduce((n,x)=>n+Number(x.net)+Number(x.tax),0);
 const submit=async(e:React.FormEvent)=>{e.preventDefault();if(busy)return;setBusy(true);try{
  if(issue)await api(path+'/shop-issue','POST',{revision:note.revision});
  else await api(path+'/shop-tax-review','POST',{revision:detail.revision,evidence_reference:evidence.trim(),lines:amounts.map((x,i)=>({line_index:i,net_minor:Number(x.net),tax_minor:Number(x.tax)})).filter(x=>x.net_minor+x.tax_minor>0)});
  setDetail(null);setIssue(false);await onChanged();
 }catch(e){error(e);}finally{setBusy(false);}};
 return <>
 {note.status==='draft'&&canApprove&&<><Button variant="secondary small" disabled={busy} onClick={open}>{t('Review credit VAT','Έλεγχος ΦΠΑ πιστωτικού')}</Button>{note.tax_status==='approved'&&<Button variant="secondary small" disabled={busy} onClick={()=>setIssue(true)}>{t('Issue credit note','Έκδοση πιστωτικού')}</Button>}</>}
 {note.status==='issued'&&note.credit_note_no&&<Button variant="secondary small" disabled={busy} onClick={async()=>{setBusy(true);try{await download(path+'/pdf?language='+(language==='el'?'el':'en'),note.credit_note_no+'.pdf');}catch(e){error(e);}finally{setBusy(false);}}}>PDF</Button>}
 {note.credit_email_status&&<small>{t('Email: ','Email: ')}{({pending:t('Queued','Σε αναμονή'),sending:t('Sending','Αποστολή'),sent:t('Sent','Απεστάλη'),dead:t('Review required','Απαιτείται έλεγχος'),not_queued:t('Not queued','Δεν προγραμματίστηκε')} as Record<string,string>)[note.credit_email_status]||t('Review required','Απαιτείται έλεγχος')}</small>}
 {(detail||issue)&&<Modal open title={issue?t('Issue credit note','Έκδοση πιστωτικού'):t('Review credit VAT','Έλεγχος ΦΠΑ πιστωτικού')} onClose={()=>{if(!busy){setDetail(null);setIssue(false);}}}>
 <form onSubmit={submit}>
 <Notice>{issue?t('A different Finance approver must issue this numbered credit note. No new refund will be sent.','Απαιτείται διαφορετικός υπεύθυνος έγκρισης. Δεν δημιουργείται νέα επιστροφή χρημάτων.'):t('Enter accountant-reviewed credit amounts in cents for the original invoice lines. The total must equal the verified refund.','Εισαγάγετε τα εγκεκριμένα ποσά σε λεπτά ανά γραμμή του αρχικού τιμολογίου. Το σύνολο πρέπει να συμφωνεί με την επιστροφή.')}</Notice>
 {!issue&&detail&&<><p>{t('Verified refund','Επαληθευμένη επιστροφή')}: {money(detail.amount_minor)}</p>{detail.lines.map((line:any,i:number)=><fieldset key={i} className="accounting-invoice-line"><strong>{line.description}</strong><p>{t('Original net / VAT','Αρχική καθαρή αξία / ΦΠΑ')}: {money(line.subtotal_minor)} / {money(line.tax_minor)}</p><Field label={t('Credit net (cents)','Καθαρή πίστωση (λεπτά)')}><input required inputMode="numeric" pattern="[0-9]+" value={amounts[i].net} onChange={e=>setAmounts(prev=>prev.map((x,j)=>j===i?{...x,net:e.target.value}:x))}/></Field><Field label={t('Credit VAT (cents)','Πίστωση ΦΠΑ (λεπτά)')}><input required inputMode="numeric" pattern="[0-9]+" value={amounts[i].tax} onChange={e=>setAmounts(prev=>prev.map((x,j)=>j===i?{...x,tax:e.target.value}:x))}/></Field></fieldset>)}<p>{t('Credit total','Σύνολο πιστωτικού')}: {money(sum)}</p><Field label={t('Accountant evidence reference','Αναφορά τεκμηρίωσης λογιστή')}><input required minLength={5} maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></Field></>}
 <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>{setDetail(null);setIssue(false);}}>{t('Cancel','Ακύρωση')}</Button><Button disabled={busy||(!issue&&(!valid||sum!==detail?.amount_minor||evidence.trim().length<5))}>{issue?t('Confirm issue','Επιβεβαίωση έκδοσης'):t('Save review','Αποθήκευση ελέγχου')}</Button></div></form></Modal>}
 </>;
}
