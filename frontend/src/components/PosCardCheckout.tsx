import React,{useState} from 'react';
import {api} from '../api';
import {automaticReceiptPrint} from './posReceiptPrinting';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Modal,Notice} from './Elements';

export default function PosCardCheckout({cart,terminal,shiftId,enabled,disabled,onChanged}:{cart:any;terminal?:any;shiftId:string;enabled:boolean;disabled:boolean;onChanged:()=>Promise<void>}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [quote,setQuote]=useState<any>(null),[attempt,setAttempt]=useState<any>(null),[sales,setSales]=useState<any[]>([]),[receipt,setReceipt]=useState<any>(null),[busy,setBusy]=useState(false),[cancelling,setCancelling]=useState<any>(null),[reason,setReason]=useState('');
 const money=(minor:number)=>(minor/100).toLocaleString(el?'el-CY':'en-CY',{style:'currency',currency:'EUR'});
 const refresh=async()=>setSales(await api('/pos/card-sales?shift_id='+encodeURIComponent(shiftId)));
 useResourceEffect(()=>{let active=true;api('/pos/card-sales?shift_id='+encodeURIComponent(shiftId)).then(rows=>{if(active)setSales(rows);}).catch(error);return()=>{active=false;};},[shiftId]);
 const review=async()=>{if(busy||!cart)return;setBusy(true);try{const result=await api('/pos/carts/'+encodeURIComponent(cart.id)+'/cash-quote','POST',{revision:cart.revision});setQuote(result);setAttempt(null);}catch(e){error(e);}finally{setBusy(false);}};
 const start=async()=>{if(busy||!quote)return;const body=attempt||{request_id:crypto.randomUUID(),revision:quote.revision,quote_fingerprint:quote.quote_fingerprint,expected_total_minor:quote.amount_total_minor};setAttempt(body);setBusy(true);try{
 const sale=await api('/pos/carts/'+encodeURIComponent(quote.cart_id)+'/start-card','POST',body);
 setSales(rows=>[sale,...rows.filter(x=>x.id!==sale.id)]);setQuote(null);setAttempt(null);await onChanged();await refresh();
 }catch(e){error(e);}finally{setBusy(false);}};
 const verify=async(sale:any)=>{if(busy)return;setBusy(true);try{const result=await api('/pos/card-sales/'+encodeURIComponent(sale.id)+'/verify','POST');if(result.receipt_id&&result.status==='completed'){setReceipt(await api('/pos/receipts/'+encodeURIComponent(result.receipt_id)));void automaticReceiptPrint(result.receipt_id,terminal,language).catch(error);await onChanged();}await refresh();}catch(e){error(e);}finally{setBusy(false);}};
 const cancel=async(e:React.FormEvent)=>{e.preventDefault();if(busy||!cancelling)return;setBusy(true);try{
 const result=await api('/pos/card-sales/'+encodeURIComponent(cancelling.id)+'/cancel','POST',{reason:reason.trim()});
 if(result.status==='cancelled'){setCancelling(null);setReason('');await onChanged();}await refresh();
 }catch(e){error(e);await refresh().catch(error);}finally{setBusy(false);}};
 return <section data-testid="pos-card-checkout">
 {enabled&&cart&&<Button disabled={busy||disabled||!cart.lines?.length||sales.length>0} onClick={review}>{t('Pay by Revolut Terminal','Πληρωμή μέσω Revolut Terminal')}</Button>}
 {sales.map(sale=><div key={sale.id}><strong>{money(sale.amount_total_minor)} · {sale.provider_phase}</strong><Notice>{t('Payment remains pending until verified. Do not collect another payment for this sale.','Η πληρωμή εκκρεμεί μέχρι να επαληθευτεί. Μην εισπράξετε ξανά.')}</Notice><Button disabled={busy||disabled||!sale.provider_intent_id} onClick={()=>void verify(sale)}>{t('Verify payment','Επαλήθευση πληρωμής')}</Button>{(sale.provider_phase==='ready'||(sale.provider_intent_id&&['awaiting_capture','review_required','cancelling'].includes(sale.provider_phase)))&&<Button variant="secondary" disabled={busy||disabled} onClick={()=>{setCancelling(sale);setReason('');}}>{sale.provider_phase==='cancelling'?t('Verify cancellation','Επαλήθευση ακύρωσης'):t('Cancel unpaid sale','Ακύρωση απλήρωτης πώλησης')}</Button>}{!sale.provider_intent_id&&<p>{t('Missing terminal reference. Manager review required.','Λείπει η αναφορά τερματικού. Απαιτείται έλεγχος.')}</p>}</div>)}
 {quote&&<Modal open title={t('Confirm terminal charge','Επιβεβαίωση χρέωσης')} onClose={()=>{if(!busy&&!attempt)setQuote(null);}}><Notice>{t('The terminal will display the exact approved amount. Do not repeat the charge if the response is uncertain.','Το τερματικό θα εμφανίσει το εγκεκριμένο ποσό. Μην επαναλάβετε τη χρέωση αν η απάντηση είναι αβέβαιη.')}</Notice>{quote.discount_minor>0&&<p>{quote.promotion_code?t('Coupon discount','Έκπτωση κουπονιού'):t('Approved discount','Εγκεκριμένη έκπτωση')}: −{money(quote.discount_minor)} · {quote.promotion_code}</p>}<p>{t('VAT','ΦΠΑ')}: {money(quote.tax_minor)}</p><h3>{money(quote.amount_total_minor)}</h3><Button disabled={busy||disabled} onClick={()=>void start()}>{attempt?t('Retry same request','Επανάληψη ίδιου αιτήματος'):t('Send to terminal','Αποστολή στο τερματικό')}</Button></Modal>}
 {cancelling&&<Modal open title={t('Cancel unpaid sale','Ακύρωση απλήρωτης πώλησης')} onClose={()=>{if(!busy)setCancelling(null);}}><form onSubmit={cancel}><Notice>{t('Stock will be released only after confirmed cancellation. If a payment was captured, use refund review instead.','Το απόθεμα αποδεσμεύεται μόνο μετά από επιβεβαιωμένη ακύρωση. Για ολοκληρωμένη πληρωμή απαιτείται έλεγχος επιστροφής.')}</Notice><Field label={t('Cancellation reason','Αιτιολογία ακύρωσης')}><textarea required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field><Button disabled={busy||reason.trim().length<5}>{t('Confirm cancellation','Επιβεβαίωση ακύρωσης')}</Button></form></Modal>}
 {receipt&&<Modal open title={t('Archived card receipt','Αρχειοθετημένη απόδειξη κάρτας')} onClose={()=>setReceipt(null)}><h3>{receipt.receipt_no}</h3><p>{receipt.issuer_snapshot.legal_name} · {receipt.issued_at}</p>{receipt.lines.map((line:any)=><p key={line.id}>{line.name} × {line.quantity} · {money(line.total_minor)}</p>)}<strong>{money(receipt.amount_total_minor)}</strong><Button onClick={()=>setReceipt(null)}>{t('Done','Ολοκλήρωση')}</Button></Modal>}
 </section>;
}
