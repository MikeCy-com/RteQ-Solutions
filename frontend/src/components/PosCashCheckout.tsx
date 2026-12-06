import React,{useState} from 'react';
import {api} from '../api';
import {automaticReceiptPrint} from './posReceiptPrinting';
import {useApp} from '../context';
import {Button,Field,Modal,Notice} from './Elements';

export default function PosCashCheckout({cart,terminal,disabled,onCompleted}:{cart:any;terminal?:any;disabled:boolean;onCompleted:(receipt:any)=>Promise<void>}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [quote,setQuote]=useState<any>(null),[tender,setTender]=useState(''),[attempt,setAttempt]=useState<any>(null),[busy,setBusy]=useState(false),[receipt,setReceipt]=useState<any>(null);
 const money=(minor:number)=>(minor/100).toLocaleString(el?'el-CY':'en-CY',{style:'currency',currency:'EUR'});
 const minor=/^\d{1,8}([.,]\d{1,2})?$/.test(tender)?Math.round(Number(tender.replace(',','.'))*100):0;
 const path='/pos/carts/'+encodeURIComponent(cart.id);
 const review=async()=>{if(busy)return;setBusy(true);try{const result=await api(path+'/cash-quote','POST',{revision:cart.revision});setQuote(result);setTender('');setAttempt(null);}catch(e){error(e);}finally{setBusy(false);}};
 const finalize=async(e:React.FormEvent)=>{e.preventDefault();if(busy||(!attempt&&minor<quote.amount_total_minor))return;const body=attempt||{request_id:crypto.randomUUID(),revision:quote.revision,quote_fingerprint:quote.quote_fingerprint,expected_total_minor:quote.amount_total_minor,tendered_minor:minor};setAttempt(body);setBusy(true);try{const result=await api(path+'/finalize-cash','POST',body);setReceipt(result);setQuote(null);setAttempt(null);void automaticReceiptPrint(result.id,terminal,language).catch(error);}catch(e){error(e);}finally{setBusy(false);}};
 return <><Button disabled={busy||disabled||!cart.lines?.length} onClick={review}>{t('Review cash sale','Έλεγχος πώλησης με μετρητά')}</Button>
 {quote&&<Modal open title={t('Confirm cash sale','Επιβεβαίωση μετρητών')} onClose={()=>{if(!busy&&!attempt)setQuote(null);}}><form onSubmit={finalize}><Notice>{t('Confirm only after physically receiving the cash. The server verifies price, VAT and stock and archives one receipt.','Επιβεβαιώστε μόνο αφού παραλάβετε τα μετρητά. Ο διακομιστής επαληθεύει τιμή, ΦΠΑ, απόθεμα και απόδειξη.')}</Notice>
 {quote.discount_minor>0&&<p>{quote.promotion_code?t('Coupon discount','Έκπτωση κουπονιού'):t('Approved discount','Εγκεκριμένη έκπτωση')}: −{money(quote.discount_minor)} · {quote.promotion_code}</p>}<p>{t('Net','Καθαρή αξία')}: {money(quote.subtotal_minor)} · {t('VAT','ΦΠΑ')}: {money(quote.tax_minor)}</p><h3>{t('Total','Σύνολο')}: {money(quote.amount_total_minor)}</h3>
 <Field label={t('Cash received (EUR)','Μετρητά που παραλήφθηκαν (EUR)')}><input required disabled={!!attempt} inputMode="decimal" value={tender} onChange={e=>setTender(e.target.value)}/></Field><p>{t('Change','Ρέστα')}: {money(Math.max(0,minor-quote.amount_total_minor))}</p>
 {attempt&&<Notice>{t('If the result is uncertain, retry the same request. Do not collect cash again.','Αν το αποτέλεσμα είναι αβέβαιο, επαναλάβετε το ίδιο αίτημα. Μην εισπράξετε ξανά.')}</Notice>}
 <Button disabled={busy||(!attempt&&minor<quote.amount_total_minor)}>{attempt?t('Retry same sale','Επανάληψη ίδιας πώλησης'):t('Finalize received cash','Ολοκλήρωση είσπραξης')}</Button></form></Modal>}
 {receipt&&<Modal open title={t('Archived receipt','Αρχειοθετημένη απόδειξη')} onClose={()=>{if(!busy){setBusy(true);void onCompleted(receipt).finally(()=>setBusy(false));}}}><h3>{receipt.receipt_no}</h3><p>{receipt.issuer_snapshot.legal_name} · {receipt.issued_at}</p>{receipt.lines.map((line:any)=><p key={line.id}>{line.name} × {line.quantity} · {money(line.total_minor)}</p>)}<p>{t('Total','Σύνολο')}: {money(receipt.amount_total_minor)} · {t('Change','Ρέστα')}: {money(receipt.change_minor)}</p><Button disabled={busy} onClick={()=>{setBusy(true);void onCompleted(receipt).finally(()=>setBusy(false));}}>{t('Done','Ολοκλήρωση')}</Button></Modal>}
 </>;
}
