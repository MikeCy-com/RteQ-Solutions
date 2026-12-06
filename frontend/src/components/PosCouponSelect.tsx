import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field} from './Elements';

export default function PosCouponSelect({cart,disabled,onChanged}:{cart:any;disabled:boolean;onChanged:(row:any)=>void}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [code,setCode]=useState(cart.coupon_code||''),[busy,setBusy]=useState(false);
 const save=async(value:string|null)=>{if(busy)return;setBusy(true);try{
 const row=await api('/pos/carts/'+encodeURIComponent(cart.id)+'/coupon','PUT',{revision:cart.revision,coupon_code:value});onChanged(row);
 }catch(e){error(e);}finally{setBusy(false);}};
 return <section data-testid="pos-coupon-select">
 <form onSubmit={e=>{e.preventDefault();void save(code.trim().toUpperCase());}}>
 <Field label={t('Shop coupon','Κουπόνι καταστήματος')}><input disabled={busy||disabled} maxLength={40} pattern="[A-Za-z0-9][A-Za-z0-9_-]{2,39}" value={code} onChange={e=>setCode(e.target.value)}/></Field>
 <Button disabled={busy||disabled||!/^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$/.test(code.trim())}>{t('Select coupon','Επιλογή κουπονιού')}</Button>
 {cart.coupon_code&&<Button type="button" variant="secondary small" disabled={busy||disabled} onClick={()=>void save(null)}>{t('Remove coupon','Αφαίρεση κουπονιού')}</Button>}
 </form>
 {cart.coupon_code&&<small>{cart.coupon_code} · {t('Selected; eligibility, discount and VAT are verified in the checkout quote.','Επιλέχθηκε· η επιλεξιμότητα, η έκπτωση και ο ΦΠΑ ελέγχονται πριν την πληρωμή.')}</small>}
 </section>;
}
