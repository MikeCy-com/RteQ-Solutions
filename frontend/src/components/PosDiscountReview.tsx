import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice} from './Elements';

export default function PosDiscountReview(){
 const {user,language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [rows,setRows]=useState<any[]|null>(null),[reason,setReason]=useState(''),[selected,setSelected]=useState(''),[busy,setBusy]=useState(false);
 const load=async()=>setRows(await api('/pos/manual-discounts/pending'));
 const refresh=async()=>{setBusy(true);try{await load();}catch(e){error(e);}finally{setBusy(false);}};
 const decide=async(row:any,decision:string)=>{setBusy(true);try{await api('/pos/carts/'+encodeURIComponent(row.id)+'/manual-discount/review','POST',{revision:row.revision,decision,reason:reason.trim()});setReason('');setSelected('');await load();}catch(e){error(e);}finally{setBusy(false);}};
 return <section className="pos-panel" data-testid="pos-discount-review"><h2>{t('Discount approvals','Εγκρίσεις εκπτώσεων')}</h2><Notice>{t('Independent manager review with MFA. Any cart change invalidates approval.','Ανεξάρτητη έγκριση υπευθύνου με MFA. Αλλαγή καλαθιού ακυρώνει την έγκριση.')}</Notice><Button variant="secondary" disabled={busy} onClick={refresh}>{t('Load pending requests','Φόρτωση αιτημάτων')}</Button>
 {rows?.length===0&&<p>{t('No pending requests','Δεν υπάρχουν αιτήματα')}</p>}
 {rows?.map(row=><div key={row.id}><strong>{(row.manual_discount.discount_minor/100).toFixed(2)} EUR · {row.manual_discount.kind}</strong><p>{row.manual_discount.reason}</p>{row.lines.map((l:any)=><p key={l.id}>{l.name} × {l.quantity} · {(l.unit_price_minor/100).toFixed(2)} EUR</p>)}{row.cashier_user_id!==user.id&&<Button variant="secondary small" onClick={()=>{setSelected(row.id);setReason('');}} disabled={busy}>{t('Review','Έλεγχος')}</Button>}
 {selected===row.id&&<><Field label={t('Review reason','Αιτιολογία ελέγχου')}><textarea value={reason} maxLength={500} onChange={e=>setReason(e.target.value)}/></Field>{['approve','reject'].map(d=><Button key={d} disabled={busy||reason.trim().length<5} onClick={()=>void decide(row,d)}>{d==='approve'?t('Approve','Έγκριση'):t('Reject','Απόρριψη')}</Button>)}</>}</div>)}
 </section>;
}
