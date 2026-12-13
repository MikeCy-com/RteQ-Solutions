import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice} from './Elements';
import EuroInput from './EuroInput';

export default function PosManualDiscount({cart,disabled,onChanged}:{cart:any;disabled:boolean;onChanged:(row:any)=>void}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [kind,setKind]=useState('percentage'),[value,setValue]=useState(''),[line,setLine]=useState(''),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const amount=kind==='percentage'?(Number.isFinite(Number(value))?Math.round(Number(value)*100):0):Number(value||0);
 const path='/pos/carts/'+encodeURIComponent(cart.id);
 const change=async(suffix:string,method:string,body?:any)=>{if(busy)return;setBusy(true);try{const row=await api(path+suffix,method,body);onChanged(row);}catch(e){error(e);}finally{setBusy(false);}};
 const request=cart.manual_discount;
 return <section data-testid="pos-manual-discount"><h3>{t('Manual discount','Χειροκίνητη έκπτωση')}</h3>
 {request&&<><Notice>{request.bound_revision!==cart.revision?t('Cart changed. Remove and request approval again.','Το καλάθι άλλαξε. Αφαιρέστε και ζητήστε νέα έγκριση.'):request.status+' · '+(request.discount_minor/100).toFixed(2)+' EUR'}</Notice>
 <Button variant="secondary small" disabled={busy||disabled} onClick={()=>void change('','GET')}>{t('Refresh approval','Ανανέωση έγκρισης')}</Button><Button variant="secondary small" disabled={busy||disabled} onClick={()=>void change('/manual-discount/remove','POST',{revision:cart.revision})}>{t('Remove request','Αφαίρεση αιτήματος')}</Button></>}
 {!request&&cart.lines?.length>0&&!cart.coupon_code&&<form onSubmit={e=>{e.preventDefault();void change('/manual-discount','POST',{revision:cart.revision,kind,value:amount,line_id:kind==='unit_override'?line:null,reason:reason.trim()});}}>
 <Field label={t('Discount type','Είδος έκπτωσης')}><select value={kind} onChange={e=>{setKind(e.target.value);setValue('');}}><option value="percentage">{t('Percentage','Ποσοστό')}</option><option value="fixed">{t('Fixed amount (EUR)','Σταθερό ποσό (EUR)')}</option><option value="unit_override">{t('Reduced unit price (EUR)','Μειωμένη τιμή μονάδας (EUR)')}</option></select></Field>
 {kind==='unit_override'&&<Field label={t('Product line','Γραμμή προϊόντος')}><select required value={line} onChange={e=>setLine(e.target.value)}><option value="">—</option>{cart.lines.map((l:any)=><option key={l.id} value={l.id}>{l.name} · {(l.unit_price_minor/100).toFixed(2)} EUR</option>)}</select></Field>}
 {kind==='percentage'?<Field label={t('Percentage (%)','Ποσοστό (%)')}><input required type="number" min="0.01" max="95" step="0.01" value={value} onChange={e=>setValue(e.target.value)}/></Field>:<Field label={t('Amount (EUR)','Ποσό (EUR)')}><EuroInput required minMinor={1} currency="EUR" value={value} onMinor={setValue}/></Field>}<Field label={t('Reason','Αιτιολογία')}><textarea required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
 <Button disabled={busy||disabled||amount<=0||(kind==='percentage'&&amount>9500)||(kind==='unit_override'&&!line)||reason.trim().length<5}>{t('Request manager approval','Αίτημα έγκρισης υπευθύνου')}</Button></form>}
 </section>;
}
