import React,{useState} from 'react';
import {api} from '../../api';
import {useApp} from '../../context';
import {Button,Field,Notice} from '../Elements';
import EuroInput from '../EuroInput';
import {useResourceEffect} from '../../hooks';

export default function OrderRefundPanel({order}:{order:any}){
 const {user,language,error}=useApp(),el=language==='el';
 const t=(en:string,gr:string)=>el?gr:en;
 const [data,setData]=useState<any>(null),[amountMinor,setAmountMinor]=useState(''),[reason,setReason]=useState(''),[ref,setRef]=useState(''),[busy,setBusy]=useState(false),[key,setKey]=useState(()=>crypto.randomUUID());
 const path='/shop/management/orders/'+encodeURIComponent(order.id)+'/refund-operation';
 const load=()=>api(path).then(setData).catch(error);
 useResourceEffect(()=>{void load();},[order.id]);
 const op=data?.operation;
 const canCreate=user.permissions.includes('shop.refunds.create');
 const canApprove=user.permissions.includes('shop.refunds.approve');
 const canCredit=canApprove&&user.permissions.includes('finance.write');
 const minor=Number(amountMinor||0);
 const command=async(suffix:string,body:any)=>{if(busy)return;setBusy(true);try{
  await api(path+suffix,'POST',body);setReason('');setRef('');if(!suffix){setAmountMinor('');setKey(crypto.randomUUID());}await load();
 }catch(e){error(e);}finally{setBusy(false);}};
 if(!data||(!data.eligible&&!op))return null;
 const completed=!op||['rejected','failed'].includes(op.state)||(op.state==='settled'&&op.credit_status==='prepared');
 const money=(n:number)=>(n/100).toLocaleString(el?'el-CY':'en-IE',{style:'currency',currency:data.currency});
 return <section className="shop-refund-operation" data-testid="shop-order-refund-operation">
 <h3>{t('Refund operation','Επιστροφή χρημάτων')}</h3>
 <p>{t('Remaining payment','Υπόλοιπο πληρωμής')}: {money(data.remaining_minor)}</p>
 {op&&<div><strong>{money(op.amount_minor)} · {op.state}</strong><p>{op.reason}</p>{op.provider_refund_id&&<small>{op.provider_refund_id}</small>}{op.credit_note_id&&<p>{t('Credit note draft','Προσχέδιο πιστωτικού')}: {op.credit_note_id}</p>}</div>}
 {completed&&data.eligible&&canCreate&&data.remaining_minor>0&&<form onSubmit={e=>{e.preventDefault();void command('',{request_id:key,amount_minor:minor,reason});}}>
 <Field label={t('Refund amount','Ποσό επιστροφής')}><EuroInput required minMinor={1} maxMinor={Number(data.remaining_minor||0)} currency={data.currency||order.currency||'EUR'} value={amountMinor} onMinor={setAmountMinor}/></Field>
 <Field label={t('Reason','Αιτιολογία')}><textarea required minLength={5} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
 <Button disabled={busy||minor<=0||minor>data.remaining_minor||reason.trim().length<5}>{t('Request refund','Αίτημα επιστροφής')}</Button></form>}
 {op?.state==='requested'&&canApprove&&op.requested_by!==user.id&&<form onSubmit={e=>{e.preventDefault();void command('/approval',{request_id:op.id,decision:'approve',reason});}}>
 <Field label={t('Review reason','Αιτιολογία ελέγχου')}><textarea required minLength={5} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
 <Button disabled={busy||reason.trim().length<5}>{t('Approve refund','Έγκριση επιστροφής')}</Button>
 <Button type="button" variant="secondary" disabled={busy||reason.trim().length<5} onClick={()=>void command('/approval',{request_id:op.id,decision:'reject',reason})}>{t('Reject','Απόρριψη')}</Button></form>}
 {op?.state==='approved'&&canApprove&&op.reviewed_by===user.id&&<><Notice>{t('Submitting will request a real refund from the payment provider.','Η υποβολή θα ζητήσει πραγματική επιστροφή από τον πάροχο πληρωμών.')}</Notice><Button disabled={busy} onClick={()=>{if(window.confirm(t('Submit this approved refund?','Υποβολή εγκεκριμένης επιστροφής;')))void command('/execute',{request_id:op.id});}}>{t('Submit to provider','Υποβολή στον πάροχο')}</Button></>}
 {op&&['submitting','processing','review_required'].includes(op.state)&&canApprove&&<form onSubmit={e=>{e.preventDefault();void command('/verify',{request_id:op.id,provider_refund_id:ref.trim()||null});}}>
 <Notice>{t('Verify the existing provider refund. Do not send a second refund if acceptance is uncertain.','Επαληθεύστε την υπάρχουσα επιστροφή. Μην υποβάλετε δεύτερη επιστροφή αν η αποδοχή είναι αβέβαιη.')}</Notice>
 {!op.provider_refund_id&&<Field label={t('Exact provider refund reference','Ακριβής αναφορά επιστροφής παρόχου')}><input required maxLength={200} value={ref} onChange={e=>setRef(e.target.value)}/></Field>}
 <Button disabled={busy||(!op.provider_refund_id&&!ref.trim())}>{t('Verify refund','Επαλήθευση επιστροφής')}</Button></form>}
 {op?.state==='settled'&&op.credit_status!=='prepared'&&canCredit&&<Button disabled={busy} onClick={()=>void command('/credit-note',{request_id:op.id})}>{t('Prepare credit note draft','Προετοιμασία πιστωτικού')}</Button>}
 {!!data.history?.length&&<details><summary>{t('Previous refund operations','Προηγούμενες επιστροφές')}</summary>{data.history.map((item:any)=><p key={item.id}>{money(item.amount_minor)} · {item.state} · {item.requested_at?.slice(0,10)}</p>)}</details>}
 </section>;
}
