import React,{useState} from 'react';
import {Copy,Link2,RefreshCw,Trash2} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Field,Modal,Notice} from './Elements';
import EuroInput from './EuroInput';

const localDateTime=(date:Date)=>{const local=new Date(date.getTime()-date.getTimezoneOffset()*60000);return local.toISOString().slice(0,16);};
const newRequestKey=()=>globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random().toString(36).slice(2)}`;

export default function InvoicePaymentLinks({invoice,canManage}:{invoice:any;canManage:boolean}){
 const{language,error}=useApp();
 const[open,setOpen]=useState(false),[rows,setRows]=useState<any[]>([]),[amountMinor,setAmountMinor]=useState(''),[expires,setExpires]=useState(()=>localDateTime(new Date(Date.now()+23*60*60*1000))),[busy,setBusy]=useState(false),[checkoutUrl,setCheckoutUrl]=useState(''),[requestKey,setRequestKey]=useState(newRequestKey);
 const el=language==='el';
 const active=rows.some(row=>['creating','setup_required','open'].includes(row.status));
 const load=()=>api(`/finance/accounting/invoices/${invoice.id}/payment-links`).then(setRows).catch(error);
 useResourceEffect(()=>{if(open)load();},[open,invoice.id]);
 const copy=async(value:string)=>{try{await navigator.clipboard.writeText(value);toast.success(el?'Ο σύνδεσμος αντιγράφηκε':'Payment link copied');}catch{setCheckoutUrl(value);}};
 const create=async(event:React.FormEvent)=>{event.preventDefault();setBusy(true);try{const result=await api(`/finance/accounting/invoices/${invoice.id}/payment-links`,'POST',{
   ...(amountMinor.trim()?{amount_minor:Number(amountMinor)}:{}),expires_at:new Date(expires).toISOString(),
   },{'Idempotency-Key':requestKey});setCheckoutUrl(result.checkout_url||'');await load();if(result.checkout_url)await copy(result.checkout_url);setAmountMinor('');setRequestKey(newRequestKey());toast.success(el?'Ο σύνδεσμος πληρωμής δημιουργήθηκε':'Payment link created');}catch(e){error(e);}finally{setBusy(false);}};
 const retrieve=async(id:string)=>{setBusy(true);try{const result=await api(`/finance/payment-links/${id}/url`);setCheckoutUrl(result.checkout_url||'');if(result.checkout_url)await copy(result.checkout_url);await load();}catch(e){error(e);}finally{setBusy(false);}};
 const retry=async(id:string)=>{setBusy(true);try{const result=await api(`/finance/payment-links/${id}/retry`,'POST');setCheckoutUrl(result.checkout_url||'');await load();if(result.checkout_url)await copy(result.checkout_url);toast.success(el?'Ο σύνδεσμος πληρωμής είναι έτοιμος':'Payment link setup retried');}catch(e){error(e);}finally{setBusy(false);}};
 const cancel=async(id:string)=>{setBusy(true);try{await api(`/finance/payment-links/${id}/cancel`,'POST');await load();toast.success(el?'Ο σύνδεσμος ακυρώθηκε':'Payment link cancelled');}catch(e){error(e);}finally{setBusy(false);}};
 return <>
  <Button variant="secondary small" data-testid={`invoice-payment-links-${invoice.id}`} onClick={()=>{setCheckoutUrl('');setOpen(true);}}><Link2 size={14}/>{el?'Σύνδεσμοι πληρωμής':'Payment links'}</Button>
  <Modal open={open} onClose={()=>setOpen(false)} title={el?'Σύνδεσμοι πληρωμής τιμολογίου':'Invoice payment links'} description={`${invoice.invoice_no} · ${invoice.customer_name||invoice.customer_id}`}>
   <section className="invoice-payment-links" data-testid="invoice-payment-links-panel">
    <Notice>{el?'Ο σύνδεσμος συλλέγει μόνο το ποσό από το ήδη εκδοθέν τιμολόγιο. Η πληρωμή καταχωρίζεται μετά την επιβεβαίωση από τον πάροχο.':'The link collects only the amount from this issued invoice. Finance records payment after provider confirmation.'}</Notice>
    {canManage&&<form onSubmit={create}>
     <Field label={el?'Ποσό (κενό = υπόλοιπο)':'Amount (blank = full balance)'}><EuroInput data-testid="payment-link-amount" minMinor={1} currency={invoice.currency||'EUR'} disabled={active} value={amountMinor} onMinor={setAmountMinor} placeholder={el?'Πλήρες υπόλοιπο':'Full remaining balance'}/></Field>
     <Field label={el?'Λήξη συνδέσμου':'Link expiry'}><input data-testid="payment-link-expiry" type="datetime-local" required disabled={active} value={expires} onChange={event=>setExpires(event.target.value)}/></Field>
     {active&&<Notice>{el?'Ο ενεργός σύνδεσμος πρέπει να ακυρωθεί ή να ολοκληρωθεί πριν δημιουργηθεί άλλος.':'Cancel or complete the active link before creating another.'}</Notice>}
     <Button data-testid="payment-link-create" disabled={busy||active}>{busy?(el?'Δημιουργία…':'Creating…'):(el?'Δημιουργία συνδέσμου':'Create payment link')}<Link2 size={15}/></Button>
    </form>}
    {checkoutUrl&&<div className="invoice-payment-link-copy" data-testid="payment-link-copy"><Field label={el?'Σύνδεσμος':'Hosted checkout link'}><input readOnly value={checkoutUrl} onFocus={event=>event.currentTarget.select()} data-testid="payment-link-url"/></Field><Button variant="secondary" data-testid="payment-link-copy-button" onClick={()=>copy(checkoutUrl)}><Copy size={14}/>{el?'Αντιγραφή':'Copy link'}</Button></div>}
    <div className="invoice-payment-link-list"><h3>{el?'Προηγούμενοι σύνδεσμοι':'Link history'}</h3>{rows.length?rows.map(row=><article key={row.id} data-testid={`payment-link-row-${row.id}`}><div><strong>{(row.amount_minor/100).toLocaleString(el?'el-GR':'en-IE',{style:'currency',currency:row.currency||'EUR'})}</strong><Badge value={row.status}/><small data-testid={`payment-link-provider-${row.id}`}>{row.provider==='revolut'?'Revolut Business':'Stripe'}</small>{row.review_code&&<small data-testid={`payment-link-review-${row.id}`}>{el?'Απαιτείται έλεγχος Οικονομικών':'Finance review'} · {row.review_code}</small>}<small><DateText value={row.expires_at}/></small></div>{row.status==='open'&&canManage&&<><Button variant="secondary small" data-testid={`payment-link-retrieve-${row.id}`} disabled={busy} onClick={()=>retrieve(row.id)}><RefreshCw size={13}/>{el?'Ανάκτηση':'Get link'}</Button><Button variant="secondary small" data-testid={`payment-link-cancel-${row.id}`} disabled={busy} onClick={()=>cancel(row.id)}><Trash2 size={13}/>{el?'Ακύρωση':'Cancel'}</Button></>}{row.status==='setup_required'&&canManage&&<Button variant="secondary small" data-testid={`payment-link-retry-${row.id}`} disabled={busy} onClick={()=>retry(row.id)}><RefreshCw size={13}/>{el?'Επανάληψη':'Retry setup'}</Button>}</article>):<p>{el?'Δεν υπάρχουν σύνδεσμοι πληρωμής.':'No payment links have been created.'}</p>}</div>
    {!canManage&&<Notice>{el?'Απαιτείται άδεια οικονομικής εγγραφής και MFA για δημιουργία, ανάκτηση ή ακύρωση συνδέσμου.':'Finance write permission and MFA are required to create, retrieve or cancel a link.'}</Notice>}
    <div className="form-actions"><Button type="button" variant="secondary" data-testid="payment-link-close" onClick={()=>setOpen(false)}>{el?'Κλείσιμο':'Close'}</Button></div>
   </section>
  </Modal>
 </>;
}
