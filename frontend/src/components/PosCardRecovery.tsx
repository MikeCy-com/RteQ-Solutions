import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice,Modal} from './Elements';

export default function PosCardRecovery({onChanged}:{onChanged:()=>Promise<void>}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [rows,setRows]=useState<any[]|null>(null),[selected,setSelected]=useState<any>(null),[busy,setBusy]=useState(false),[reason,setReason]=useState(''),[order,setOrder]=useState(''),[intent,setIntent]=useState('');
 const load=async()=>setRows(await api('/pos/card-sales/recovery'));
 const refresh=async()=>{setBusy(true);try{await load();}catch(e){error(e);}finally{setBusy(false);}};
 const command=async(suffix:string,body?:any)=>{if(!selected||busy)return;setBusy(true);try{const result=await api('/pos/card-sales/'+encodeURIComponent(selected.id)+'/'+suffix,'POST',body);if(result.status==='pending_provider_payment')setSelected(result);else setSelected(null);await load();await onChanged();}catch(e){error(e);await load().catch(error);}finally{setBusy(false);}};
 return <section className="pos-panel" data-testid="pos-card-recovery"><h2>{t('Card payment recovery','Ανάκτηση πληρωμών κάρτας')}</h2><p>{t('Manager review requires MFA and authoritative provider evidence. No second charge is sent.','Ο έλεγχος απαιτεί MFA και επιβεβαίωση παρόχου. Δεν αποστέλλεται δεύτερη χρέωση.')}</p><Button variant="secondary" disabled={busy} onClick={refresh}>{t('Load pending payments','Φόρτωση εκκρεμών πληρωμών')}</Button>
 {rows&&rows.length===0&&<p>{t('No pending payments','Δεν υπάρχουν εκκρεμότητες')}</p>}
 {rows?.map(row=><div key={row.id}><strong>{row.terminal_name||row.terminal_id} · {(row.amount_total_minor/100).toFixed(2)} {row.currency}</strong><p>{row.provider_phase} · {row.created_at}</p><Button variant="secondary small" disabled={busy} onClick={()=>{setSelected(row);setOrder(row.provider_order_id||'');setIntent(row.provider_intent_id||'');setReason('');}}>{t('Review','Έλεγχος')}</Button></div>)}
 {selected&&<Modal open title={t('Review pending card payment','Έλεγχος εκκρεμούς πληρωμής')} onClose={()=>{if(!busy)setSelected(null);}}><Notice>{t('Enter only exact references from Revolut. A captured or authorised payment must not be cancelled as unpaid.','Εισαγάγετε μόνο τις ακριβείς αναφορές Revolut. Εγκεκριμένη ή ολοκληρωμένη πληρωμή δεν ακυρώνεται ως απλήρωτη.')}</Notice>
 <Field label={t('Provider order UUID','UUID παραγγελίας')}><input disabled={busy||!!selected.provider_order_id} value={order} onChange={e=>setOrder(e.target.value)}/></Field><Field label={t('Provider intent UUID','UUID πληρωμής')}><input disabled={busy||!!selected.provider_intent_id} value={intent} onChange={e=>setIntent(e.target.value)}/></Field><Field label={t('Reason','Αιτιολογία')}><textarea minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
 {(!selected.provider_order_id||!selected.provider_intent_id)&&<Button disabled={busy||!order.trim()||!intent.trim()||reason.trim().length<5} onClick={()=>void command('recover',{provider_order_id:order.trim(),provider_intent_id:intent.trim(),reason:reason.trim()})}>{t('Verify and recover references','Επαλήθευση αναφορών')}</Button>}
 {selected.provider_intent_id&&<Button disabled={busy} onClick={()=>void command('manager-verify')}>{t('Verify payment','Επαλήθευση πληρωμής')}</Button>}
 {(selected.provider_phase==='ready'||selected.provider_intent_id)&&<Button variant="secondary" disabled={busy||reason.trim().length<5} onClick={()=>void command('manager-cancel',{reason:reason.trim()})}>{t('Verify unpaid cancellation','Επαλήθευση ακύρωσης')}</Button>}
 </Modal>}
 </section>;
}
