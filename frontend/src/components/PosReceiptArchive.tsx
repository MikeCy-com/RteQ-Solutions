import React,{useState} from 'react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice,Modal} from './Elements';
import {desktopPrintingAvailable,printArchivedReceipt} from './posReceiptPrinting';

export default function PosReceiptArchive({terminal,shifts}:{terminal:any;shifts:any[]}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [shift,setShift]=useState(''),[rows,setRows]=useState<any[]>([]),[loaded,setLoaded]=useState(false),[selected,setSelected]=useState<any>(null),[busy,setBusy]=useState(false);
 const money=(minor:number)=>(minor/100).toFixed(2)+' EUR';
 const load=async()=>{if(!shift||busy)return;setBusy(true);try{setRows(await api('/pos/receipts?shift_id='+encodeURIComponent(shift)));setLoaded(true);}catch(e){error(e);}finally{setBusy(false);}};
 const print=async()=>{if(!selected||busy)return;setBusy(true);try{await printArchivedReceipt(selected.id,terminal,language,true);toast.success(t('Copy sent to printer','Το αντίγραφο στάλθηκε στον εκτυπωτή'));}catch(e){error(e);}finally{setBusy(false);}};
 return <section className="pos-panel" data-testid="pos-receipt-archive"><h2>{t('Receipt archive','Αρχείο αποδείξεων')}</h2><Notice>{t('Reprints are marked copies. No sale, payment or receipt number is created.','Οι επανεκτυπώσεις σημειώνονται ως αντίγραφα. Δεν δημιουργείται πώληση, πληρωμή ή νέος αριθμός.')}</Notice>
 <Field label={t('Cashier shift','Βάρδια ταμία')}><select value={shift} onChange={e=>{setShift(e.target.value);setRows([]);setLoaded(false);}}><option value="">—</option>{shifts.map(r=><option key={r.id} value={r.id}>{r.terminal_name} · {r.cashier_name} · {r.opened_at?.slice(0,16)}</option>)}</select></Field><Button disabled={!shift||busy} onClick={load}>{t('Load receipts','Φόρτωση αποδείξεων')}</Button>
 {loaded&&!rows.length&&<p>{t('No receipts','Δεν υπάρχουν αποδείξεις')}</p>}
 {rows.map(r=><div key={r.id}><strong>{r.receipt_no} · {money(r.amount_total_minor)}</strong><small> · {r.payment_method} · {r.issued_at}</small><Button variant="secondary small" onClick={()=>setSelected(r)}>{t('View','Προβολή')}</Button></div>)}
 {selected&&<Modal open title={selected.receipt_no} onClose={()=>!busy&&setSelected(null)}><p>{selected.issuer_snapshot.legal_name} · {selected.issued_at}</p>{selected.lines.map((l:any)=><p key={l.id}>{l.name} × {l.quantity} · {money(l.total_minor)}</p>)}<p>{t('VAT','ΦΠΑ')}: {money(selected.tax_minor)}</p><strong>{money(selected.amount_total_minor)}</strong><Button disabled={busy||!desktopPrintingAvailable()||!terminal?.receipt_printer_name} onClick={print}>{t('Print marked copy','Εκτύπωση αντιγράφου')}</Button></Modal>}
 </section>;
}
