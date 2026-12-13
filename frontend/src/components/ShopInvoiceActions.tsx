import EuroInput from './EuroInput';
import React,{useState} from 'react';
import {Download,FileText,Check} from 'lucide-react';
import {toast} from 'sonner';
import {api,download} from '../api';
import {Button,Field,Modal,Notice} from './Elements';

export default function ShopInvoiceActions({invoice,user,language,error,onChanged}:{invoice:any;user:any;language:string;error:(e:any)=>void;onChanged:()=>Promise<unknown>}){
 const t=(en:string,el:string)=>language==='el'?el:en;
 const[mode,setMode]=useState<'review'|'issue'|null>(null),[busy,setBusy]=useState(false),[evidence,setEvidence]=useState('');
 const[lines,setLines]=useState<{tax:string;treatment:string}[]>([]);
 const canApprove=user.permissions.includes('finance.approve');
 const path='/finance/accounting/invoices/'+encodeURIComponent(invoice.id);
 const openReview=()=>{setLines((invoice.lines||[]).map((line:any)=>({tax:line.tax_minor==null?'':String(line.tax_minor),treatment:line.tax_treatment==='pending_review'?'':line.tax_treatment||''})));setEvidence('');setMode('review');};
 const valid=lines.length>0&&lines.every(line=>/^\d+$/.test(line.tax)&&Number.isSafeInteger(Number(line.tax))&&Number(line.tax)<=10000000000&&line.treatment.trim().length>=2&&line.treatment.trim().toLowerCase()!=='pending_review')&&evidence.trim().length>=5;
 const submit=async(e:React.FormEvent)=>{e.preventDefault();if(busy||!mode||(mode==='review'&&!valid))return;setBusy(true);try{
  await api(path+(mode==='review'?'/shop-tax-review':'/shop-issue'),'POST',mode==='review'?{revision:invoice.revision,lines:lines.map(line=>({tax_minor:Number(line.tax),tax_treatment:line.treatment.trim()})),evidence_reference:evidence.trim()}:{revision:invoice.revision});
  setMode(null);await onChanged();toast.success(t('Invoice saved','Το τιμολόγιο αποθηκεύτηκε'));
 }catch(e){error(e);}finally{setBusy(false);}};
 if(!invoice.shop_order_id)return null;
 return <>
  {invoice.status==='draft'&&canApprove&&<><Button variant="secondary small" data-testid={'shop-tax-review-'+invoice.id} onClick={openReview}><FileText size={14}/>{t('Review VAT','Έλεγχος ΦΠΑ')}</Button>
  {invoice.tax_status==='approved'&&<Button variant="secondary small" data-testid={'shop-invoice-issue-'+invoice.id} onClick={()=>setMode('issue')}><Check size={14}/>{t('Issue invoice','Έκδοση τιμολογίου')}</Button>}</>}
  {invoice.invoice_no&&['issued','paid','partially_paid','overdue'].includes(invoice.status)&&<Button variant="secondary small" data-testid={'shop-invoice-pdf-'+invoice.id} disabled={busy} onClick={async()=>{setBusy(true);try{await download(path+'/pdf?language='+encodeURIComponent(language==='el'?'el':'en'),invoice.invoice_no+'.pdf');}catch(e){error(e);}finally{setBusy(false);}}}><Download size={14}/>PDF</Button>}
  {invoice.invoice_email_status&&<small data-testid={'shop-invoice-email-'+invoice.id}>{t('Email: ','Email: ')}{({pending:t('Queued','Σε αναμονή'),sending:t('Sending','Αποστολή'),sent:t('Sent','Απεστάλη'),dead:t('Review required','Απαιτείται έλεγχος'),not_queued:t('Not queued','Δεν προγραμματίστηκε')} as Record<string,string>)[invoice.invoice_email_status]||t('Review required','Απαιτείται έλεγχος')}</small>}
  {mode&&<Modal open title={mode==='review'?t('Review invoice VAT','Έλεγχος ΦΠΑ τιμολογίου'):t('Issue Shop invoice','Έκδοση τιμολογίου καταστήματος')} onClose={()=>{if(!busy)setMode(null);}}>
   <form onSubmit={submit}>
    <Notice>{mode==='review'?t('Use the accountant-approved treatment and tax amount in euros for each line. The total must equal the verified payment.','Χρησιμοποιήστε την εγκεκριμένη φορολογική μεταχείριση και το ποσό ΦΠΑ σε ευρώ για κάθε γραμμή. Το σύνολο πρέπει να συμφωνεί με την επαληθευμένη πληρωμή.'):t('A different Finance approver must issue this invoice. Issuance assigns a fiscal number and allocates the verified payment.','Η έκδοση απαιτεί διαφορετικό υπεύθυνο έγκρισης. Αποδίδεται αριθμός τιμολογίου και κατανεμένεται η επαληθευμένη πληρωμή.')}</Notice>
    {mode==='review'&&<>{lines.map((line,i)=><fieldset className="accounting-invoice-line" key={i}><strong>{invoice.lines[i].description}</strong><p>{t('Net','Καθαρή αξία')}: {(Number(invoice.lines[i].subtotal_minor)/100).toFixed(2)} {invoice.currency}</p>
     <Field label={t('Tax (€)','ΦΠΑ (€)')}><EuroInput currency={invoice.currency} required value={line.tax} onMinor={digits=>setLines(prev=>prev.map((l,n)=>n===i?{...l,tax:digits}:l))}/></Field>
     <Field label={t('Approved tax treatment','Εγκεκριμένη φορολογική μεταχείριση')}><input required minLength={2} maxLength={120} value={line.treatment} onChange={e=>setLines(prev=>prev.map((l,n)=>n===i?{...l,treatment:e.target.value}:l))}/></Field>
    </fieldset>)}<Field label={t('Accountant evidence reference','Αναφορά τεκμηρίωσης λογιστή')}><input required minLength={5} maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></Field></>}
    <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setMode(null)}>{t('Cancel','Ακύρωση')}</Button><Button disabled={busy||(mode==='review'&&!valid)}>{mode==='review'?t('Save review','Αποθήκευση ελέγχου'):t('Confirm issue','Επιβεβαίωση έκδοσης')}</Button></div>
   </form>
  </Modal>}
 </>;
}
