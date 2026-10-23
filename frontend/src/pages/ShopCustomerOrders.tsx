import React,{useState} from 'react';
import {Navigate} from 'react-router-dom';
import {RotateCcw} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Empty,Field,FormActions,Modal,PageHeading} from '../components/Elements';
import '../components/shop/returns.css';

const ACTIVE_RETURN_STATES=new Set(['requested','approved','received','inspected']);
const lineKey=(item:any)=>`${item.product_id||''}:${item.variant_id||''}`;

export default function ShopCustomerOrders(){
 const{language,user,error}=useApp();
 const[orders,setOrders]=useState<any[]>([]),[returns,setReturns]=useState<any[]>([]),[selected,setSelected]=useState<any>(null),[reason,setReason]=useState(''),[quantities,setQuantities]=useState<Record<string,number>>({}),[busy,setBusy]=useState(false);
 const L=(en:string,el:string)=>language==='el'?el:en;
 const load=async()=>{try{const[orderRows,returnRows]=await Promise.all([api('/shop/customer/orders'),api('/shop/customer/returns')]);setOrders(orderRows);setReturns(returnRows);}catch(e){error(e);}};
 useResourceEffect(()=>{void load();},[user.id]);
 const activeOrders=new Set(returns.filter(row=>ACTIVE_RETURN_STATES.has(row.status)).map(row=>row.order_id));
 const openReturn=(order:any)=>{setSelected(order);setReason('');setQuantities({});};
 const closeReturn=()=>{if(busy)return;setSelected(null);setReason('');setQuantities({});};
 const submitReturn=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;const items=(selected.items||[]).filter((item:any)=>Number(quantities[lineKey(item)]||0)>0).map((item:any)=>({product_id:item.product_id,variant_id:item.variant_id||null,quantity:Number(quantities[lineKey(item)])}));if(!items.length){error(new Error(L('Choose at least one item and quantity.','Επιλέξτε τουλάχιστον ένα είδος και ποσότητα.')));return;}setBusy(true);try{await api('/shop/customer/returns','POST',{order_id:selected.id,reason:reason.trim(),items},{'Idempotency-Key':crypto.randomUUID()});toast.success(L('Return request sent for review.','Το αίτημα επιστροφής στάλθηκε για έλεγχο.'));setSelected(null);await load();}catch(e){error(e);}finally{setBusy(false);}};
 const eligibleItems=(order:any)=>(order.items||[]).filter((item:any)=>item.product_id&&Number(item.quantity)>0);
 if(!user.roles.length||user.roles.some((role:string)=>!['customer','dealer'].includes(role)))return <Navigate to="/workspace/shop/orders" replace/>;
 return <>
  <PageHeading title={L('Shop orders','Παραγγελίες καταστήματος')} subtitle={L('Review your shop purchases and request a return for eligible orders. Every request is reviewed by RTEQ staff.','Δείτε τις αγορές σας και ζητήστε επιστροφή για επιλέξιμες παραγγελίες. Κάθε αίτημα ελέγχεται από το προσωπικό της RTEQ.')}/>
  <section className="shop-customer-orders" data-testid="shop-customer-orders">
   <h2>{L('Orders','Παραγγελίες')}</h2>
   {orders.length?<div className="table-wrap"><table><thead><tr><th>{L('Order','Παραγγελία')}</th><th>{L('Date','Ημερομηνία')}</th><th>{L('Items','Είδη')}</th><th>{L('Payment','Πληρωμή')}</th><th>{L('Status','Κατάσταση')}</th><th>{L('Actions','Ενέργειες')}</th></tr></thead><tbody>{orders.map(order=>{const canRequest=order.return_request_eligible&&!activeOrders.has(order.id)&&eligibleItems(order).length>0;return <tr key={order.id} data-testid={`shop-customer-order-${order.id}`}><td><strong>{order.order_no||order.id}</strong></td><td><DateText value={order.created_at}/></td><td>{(order.items||[]).reduce((sum:number,item:any)=>sum+Number(item.quantity||0),0)}</td><td><Badge value={order.payment_status||'pending'}/></td><td><Badge value={order.fulfilment_status||'not_started'}/></td><td>{canRequest?<Button variant="secondary small" data-testid={`request-shop-return-${order.id}`} onClick={()=>openReturn(order)}><RotateCcw size={14}/>{L('Request return','Αίτημα επιστροφής')}</Button>:activeOrders.has(order.id)?<Badge value={returns.find(row=>row.order_id===order.id&&ACTIVE_RETURN_STATES.has(row.status))?.status||'requested'}/>:<span>—</span>}</td></tr>;})}</tbody></table></div>:<Empty title={L('No shop orders yet','Δεν υπάρχουν ακόμη παραγγελίες καταστήματος')}/>}
  </section>
  <section className="shop-customer-returns" data-testid="shop-customer-returns">
   <h2>{L('Return requests','Αιτήματα επιστροφής')}</h2>
   {returns.length?<div className="table-wrap"><table><thead><tr><th>{L('Request','Αίτημα')}</th><th>{L('Order','Παραγγελία')}</th><th>{L('Date','Ημερομηνία')}</th><th>{L('Items','Είδη')}</th><th>{L('Status','Κατάσταση')}</th><th>{L('Reason','Αιτιολογία')}</th></tr></thead><tbody>{returns.map(row=><tr key={row.id} data-testid={`shop-customer-return-${row.id}`}><td>{row.return_no}</td><td>{row.order_no||row.order_id}</td><td><DateText value={row.created_at}/></td><td>{(row.items||[]).map((item:any)=>`${item.title} × ${item.requested_quantity}`).join(', ')}</td><td><Badge value={row.status}/></td><td>{row.decision_reason||row.reason}</td></tr>)}</tbody></table></div>:<Empty title={L('No return requests','Δεν υπάρχουν αιτήματα επιστροφής')}/>}
  </section>
  <Modal open={!!selected} onClose={closeReturn} title={L('Request a return','Αίτημα επιστροφής')} description={selected?.order_no}>
   <form onSubmit={submitReturn}>
    <p className="shop-return-review-note">{L('Your request will be reviewed. This form does not issue a refund or change stock.','Το αίτημά σας θα ελεγχθεί. Η φόρμα δεν εκδίδει επιστροφή χρημάτων ούτε αλλάζει το απόθεμα.')}</p>
    {(selected?.items||[]).filter((item:any)=>item.product_id&&Number(item.quantity)>0).map((item:any)=><Field key={lineKey(item)} label={`${item.title||item.name||item.sku||item.product_id} · ${L('Purchased','Αγοράστηκαν')}: ${item.quantity}`}><input data-testid={`shop-return-quantity-${lineKey(item)}`} type="number" min={0} max={item.quantity} step={1} value={quantities[lineKey(item)]||0} onChange={event=>setQuantities({...quantities,[lineKey(item)]:Math.max(0,Math.min(Number(item.quantity),Number(event.target.value||0)))})}/></Field>)}
    <Field label={L('Return reason','Αιτιολογία επιστροφής')}><textarea data-testid="shop-return-reason" required minLength={5} maxLength={2000} value={reason} onChange={event=>setReason(event.target.value)}/></Field>
    <FormActions busy={busy||!reason.trim()||!Object.values(quantities).some(value=>value>0)} onClose={closeReturn}/>
   </form>
  </Modal>
 </>;
}
