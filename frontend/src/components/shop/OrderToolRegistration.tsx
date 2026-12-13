import React,{useState} from 'react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {Button,Field} from '../Elements';

type Unit={product_id:string;variant_id?:string;unit:number};
type Props={order:any;onChanged:(patch:any)=>void};
export default function OrderToolRegistration({order,onChanged}:Props){
 const {language,error}=useApp();
 const tr=(en:string,el:string)=>language==='el'?el:en;
 const [brand,setBrand]=useState(''),[serial,setSerial]=useState(''),[choice,setChoice]=useState('');
 const [busy,setBusy]=useState(false);
 if(!order.tool_registration_status||order.payment_status!=='paid'||['cancelled','canceled'].includes(order.status)||order.fulfilment_status==='cancelled')return null;
 const completed:Unit[]=order.tool_registrations||[];
 const remaining=(order.items||[]).filter((line:any)=>line.requires_tool_registration)
  .flatMap((line:any)=>Array.from({length:line.quantity},(_,i)=>{
   const unit:Unit={product_id:line.product_id,variant_id:line.variant_id,unit:i+1};
   return {unit,key:JSON.stringify(unit),name:[line.title,line.variant_sku||line.sku,'#'+unit.unit].filter(Boolean).join(' · ')};
  })).filter(({unit}:{unit:Unit})=>!completed.some(saved=>saved.product_id===unit.product_id&&
    (saved.variant_id||null)===(unit.variant_id||null)&&saved.unit===unit.unit));
 const selected=remaining.find((item:any)=>item.key===choice)||remaining[0];
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();
  if(!selected||busy)return;
  setBusy(true);
  try{
   const updated=await api('/shop/management/orders/'+encodeURIComponent(order.id)+'/tools','POST',{
    ...selected.unit,brand:brand.trim(),serial_number:serial.trim()
   });
   onChanged(updated);setSerial('');setBrand('');setChoice('');
   toast.success(tr('Tool registered to the buyer','Το εργαλείο καταχωρήθηκε στον αγοραστή'));
  }catch(err){error(err);}finally{setBusy(false);}
 };
 return <section className="shop-register-tools" data-testid="order-tools">
  <h3>{tr('Tool registration','Καταχώριση εργαλείων')}</h3>
  <p>{tr('Purchasing account','Λογαριασμός αγοράς')} · {order.customer_name||order.customer_id}</p>
  {order.tool_registration_status==='complete'?<p role="status">{tr('All tools registered','Καταχωρήθηκαν όλα τα εργαλεία')}</p>:
   !order.tool_registrations?<p>{tr('Ask authorised staff to register the tools before shipping.','Ζητήστε καταχώριση από εξουσιοδοτημένο προσωπικό πριν την αποστολή.')}</p>:
   selected&&<form onSubmit={submit}>
    <Field label={tr('Tool to register','Εργαλείο για καταχώριση')}>
     <select required disabled={busy} value={selected.key} onChange={e=>{setChoice(e.target.value);setSerial('');setBrand('');}}>
      {remaining.map((item:any)=><option key={item.key} value={item.key}>{item.name}</option>)}
     </select>
    </Field>
    <Field label={tr('Brand','Μάρκα')}><input required disabled={busy} maxLength={120} value={brand} onChange={e=>setBrand(e.target.value)}/></Field>
    <Field label={tr('Serial number','Σειριακός αριθμός')}><input required disabled={busy} autoComplete="off" minLength={2} maxLength={160} value={serial} onChange={e=>setSerial(e.target.value)}/></Field>
    <Button type="submit" disabled={busy||!brand.trim()||serial.trim().length<2}>{tr('Register tool','Καταχώριση εργαλείου')}</Button>
   </form>}
 </section>;
}
