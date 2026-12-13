import React,{useState} from 'react';
import '../portal-commerce.css';
import {Link,Navigate,useSearchParams} from 'react-router-dom';
import {RotateCcw} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Empty,Field,FormActions,Modal,Notice,PageHeading} from '../components/Elements';
import {money} from '../components/customer360/FinancePanel';
import {OrderProgress} from '../components/shop/OrderProgress';
import ShipmentPanel from '../components/shop/ShipmentPanel';
import {shopOrderAddressLines,shopOrderLineTotalMinor} from '../shop-order-details';
import '../components/shop/returns.css';

const ACTIVE_RETURN_STATES=new Set(['requested','approved','received','inspected']);
const lineKey=(item:any)=>`${item.product_id||''}:${item.variant_id||''}`;

export default function ShopCustomerOrders(){
 const{language,user,error}=useApp();
 const[params,setParams]=useSearchParams();
 const[orders,setOrders]=useState<any[]>([]),[returns,setReturns]=useState<any[]>([]),[selected,setSelected]=useState<any>(null),[detail,setDetail]=useState<any>(null),[reason,setReason]=useState(''),[quantities,setQuantities]=useState<Record<string,number>>({}),[busy,setBusy]=useState(false);
 const L=(en:string,el:string)=>language==='el'?el:en;
 const [query,search]=useState(''),[filter,choose]=useState(''),[status,setStatus]=useState('loading');
 const load=async()=>{setStatus('loading');try{const[orderRows,returnRows]=await Promise.all([api('/shop/customer/orders'),api('/shop/customer/returns')]);setOrders(orderRows);setReturns(returnRows);setStatus('ready');const requestedOrderId=params.get('order_id');if(requestedOrderId)setDetail(orderRows.find((order:any)=>order.id===requestedOrderId)||null);}catch(e){setStatus('failed');error(e);}};
 useResourceEffect(()=>{void load();},[user.id,params.get('order_id')]);
 const activeOrders=new Set(returns.filter(row=>ACTIVE_RETURN_STATES.has(row.status)).map(row=>row.order_id));
 const filters=[['',L('All','Όλες')],['paid',L('Paid','Πληρωμένες')],['pending',L('Payment pending','Σε αναμονή πληρωμής')],['return',L('Open returns','Ανοιχτές επιστροφές')]];
 const matches=(order:any,key:string)=>!key||(key==='return'?activeOrders.has(order.id):(order.payment_status||'pending')===key);
 const visible=orders.filter(order=>matches(order,filter)&&[order.id,order.order_no,order.fulfilment_status,order.created_at,...(order.items||[]).map((i:any)=>[i.title,i.sku,i.variant_sku].join(' '))].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
 const openReturn=(order:any)=>{setSelected(order);setReason('');setQuantities({});};
 const closeReturn=()=>{if(busy)return;setSelected(null);setReason('');setQuantities({});};
 const closeDetails=()=>{setDetail(null);if(params.has('order_id'))setParams(previous=>{const next=new URLSearchParams(previous);next.delete('order_id');return next;},{replace:true});};
 const submitReturn=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;const items=(selected.items||[]).filter((item:any)=>Number(quantities[lineKey(item)]||0)>0).map((item:any)=>({product_id:item.product_id,variant_id:item.variant_id||null,quantity:Number(quantities[lineKey(item)])}));if(!items.length){error(new Error(L('Choose at least one item and quantity.','Επιλέξτε τουλάχιστον ένα είδος και ποσότητα.')));return;}setBusy(true);try{await api('/shop/customer/returns','POST',{order_id:selected.id,reason:reason.trim(),items},{'Idempotency-Key':crypto.randomUUID()});toast.success(L('Return request sent for review.','Το αίτημα επιστροφής στάλθηκε για έλεγχο.'));setSelected(null);await load();}catch(e){error(e);}finally{setBusy(false);}};
 const eligibleItems=(order:any)=>(order.items||[]).filter((item:any)=>item.product_id&&Number(item.quantity)>0);
 if(!user.roles.length||user.roles.some((role:string)=>!['customer','dealer'].includes(role)))return <Navigate to="/workspace/shop/orders" replace/>;
 return <>
  <PageHeading title={L('Shop orders','Παραγγελίες καταστήματος')} subtitle={L('Review your shop purchases and request a return for eligible orders. Every request is reviewed by RTEQ staff.','Δείτε τις αγορές σας και ζητήστε επιστροφή για επιλέξιμες παραγγελίες. Κάθε αίτημα ελέγχεται από το προσωπικό της RTEQ.')}/>
  <section className="shop-customer-orders" data-testid="shop-customer-orders">
   <div className="rq-heading"><h2>{L('Orders','Παραγγελίες')}</h2><Link className="btn secondary small" to="/portal/shop">{L('My shop','Το κατάστημά μου')}</Link></div>
   <div className="rq-actions rq-filter">{filters.map(([id,label])=><button type="button" className={'btn small '+(filter===id?'primary':'secondary')} key={id} aria-pressed={filter===id} onClick={()=>choose(id)}>{label} · {orders.filter(order=>matches(order,id)).length}</button>)}
   <input type="search" aria-label={L('Search orders','Αναζήτηση παραγγελιών')} placeholder={L('Order, product or SKU','Παραγγελία, προϊόν ή SKU')} value={query} onChange={e=>search(e.target.value)}/></div>
   {status==='loading'?<p role="status">{L('Loading orders…','Φόρτωση…')}</p>:status==='failed'?<Button onClick={load}>{L('Retry orders','Επανάληψη')}</Button>:visible.length?<div className="table-wrap"><table><thead><tr><th>{L('Order','Παραγγελία')}</th><th>{L('Date','Ημερομηνία')}</th><th>{L('Items','Είδη')}</th><th>{L('Payment','Πληρωμή')}</th><th>{L('Status','Κατάσταση')}</th><th>{L('Actions','Ενέργειες')}</th></tr></thead><tbody>{visible.map(order=>{const canRequest=order.return_request_eligible&&!activeOrders.has(order.id)&&eligibleItems(order).length>0;return <tr key={order.id} data-testid={`shop-customer-order-${order.id}`}><td><strong>{order.order_no||order.id}</strong>
      <small className="rq-line">{order.items?.[0]?.title}{order.items?.length>1?' +'+(order.items.length-1):''}</small>
      {Number.isInteger(order.amount_total_minor)&&/^[A-Z]{3}$/.test(order.currency||'')&&<strong>{(order.amount_total_minor/100).toLocaleString(language==='el'?'el-GR':'en-IE',{style:'currency',currency:order.currency})}</strong>}</td><td><DateText value={order.created_at}/></td><td>{(order.items||[]).reduce((sum:number,item:any)=>sum+Number(item.quantity||0),0)} {L('items','είδη')}</td><td><Badge value={order.payment_status||'pending'}/>
     {['revolut','stripe'].includes(order.provider)&&<small data-testid={'customer-order-provider-'+order.id} style={{display:'block'}}>
      {order.payment_status==='paid'?(L('Paid via','Πληρώθηκε μέσω')):(L('Provider','Πάροχος'))}
      {' '}{order.provider==='revolut'?'Revolut Business':'Stripe'}
     </small>}</td><td><Badge value={order.is_sales_order?L('Pending tax review','Εκκρεμεί φορολογικός έλεγχος'):order.fulfilment_status||'not_started'}/><OrderProgress order={order} language={language}/></td><td><div className="shop-customer-order-actions"><Button variant="secondary small" data-testid={`shop-customer-order-details-${order.id}`} onClick={()=>setDetail(order)}>{L('Details','Λεπτομέρειες')}</Button>{canRequest?<Button variant="secondary small" data-testid={`request-shop-return-${order.id}`} onClick={()=>openReturn(order)}><RotateCcw size={14}/>{L('Request return','Αίτημα επιστροφής')}</Button>:activeOrders.has(order.id)?<Badge value={returns.find(row=>row.order_id===order.id&&ACTIVE_RETURN_STATES.has(row.status))?.status||'requested'}/>:null}</div></td></tr>;})}</tbody></table></div>:<Empty title={orders.length?L('No matching orders','Δεν βρέθηκαν παραγγελίες'):L('No shop orders yet','Δεν υπάρχουν ακόμη παραγγελίες καταστήματος')}/>}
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
  <Modal open={!!detail} onClose={closeDetails} title={detail?.order_no||detail?.id} description={detail?new Date(detail.created_at).toLocaleString(language==='el'?'el-CY':'en-IE'):undefined}>
   {detail&&<div className="shop-customer-order-detail" data-testid="shop-customer-order-detail">
    <div className="shop-customer-order-status"><div><small>{L('Payment','Πληρωμή')}</small><Badge value={detail.payment_status||'pending'}/>
      {['revolut','stripe'].includes(detail.provider)&&<small>{detail.provider==='revolut'?'Revolut Business':'Stripe'}</small>}
     </div><div><small>{L('Fulfilment','Εκτέλεση')}</small><Badge value={detail.fulfilment_status||'not_started'}/></div></div>
    <OrderProgress order={detail} language={language} detail/>
    {detail.is_sales_order&&<><Notice>{L('You accepted this direct-sales order. RTEQ is reviewing tax treatment. No payment has been requested, no invoice has been issued, and fulfillment has not started.','Αποδεχθήκατε αυτή την παραγγελία απευθείας πώλησης. Η RTEQ ελέγχει τη φορολογική μεταχείριση. Δεν ζητήθηκε πληρωμή, δεν εκδόθηκε τιμολόγιο και δεν ξεκίνησε η εκτέλεση.')}</Notice>{detail.sales_order_option_title&&<p><strong>{L('Selected package','Επιλεγμένο πακέτο')}:</strong> {detail.sales_order_option_title}</p>}</>}
    <h3>{L('Order items','Είδη παραγγελίας')}</h3>
    <div className="table-wrap"><table><thead><tr><th>{L('Item','Είδος')}</th><th>{L('SKU','SKU')}</th><th>{L('Quantity','Ποσότητα')}</th><th>{L('Line total','Σύνολο γραμμής')}</th></tr></thead><tbody>{(detail.items||[]).map((item:any,index:number)=><tr key={item.id||`${item.product_id}-${item.variant_id||''}-${index}`} data-testid={`shop-customer-order-detail-item-${index}`}><td>{item.title||item.name||item.product_id}</td><td>{item.variant_sku||item.sku||'—'}</td><td>{item.quantity}</td><td>{typeof shopOrderLineTotalMinor(item)==='number'?money(shopOrderLineTotalMinor(item),detail.currency||'EUR',language):'—'}</td></tr>)}</tbody></table></div>
    <dl className="shop-customer-order-totals">{[['subtotal_minor',detail.subtotal_minor],['discount_minor',detail.discount_minor],['tax_minor',detail.tax_minor],['shipping_minor',detail.shipping_minor],['total_minor',detail.total_minor??detail.amount_total_minor],['refunded_minor',detail.refunded_minor]].filter(([,value]:any)=>typeof value==='number').map(([key,value]:any)=><div key={key}><dt>{L(({subtotal_minor:'Subtotal',discount_minor:'Discount',tax_minor:'Tax',shipping_minor:'Shipping',total_minor:'Total',refunded_minor:'Refunded'} as any)[key],({subtotal_minor:'Υποσύνολο',discount_minor:'Έκπτωση',tax_minor:'Φόρος',shipping_minor:'Αποστολή',total_minor:'Σύνολο',refunded_minor:'Επιστροφή'} as any)[key])}</dt><dd>{money(value,detail.currency||'EUR',language)}</dd></div>)}</dl>
    {detail.is_sales_order&&typeof detail.net_subtotal_minor==='number'&&<p><strong>{L('Net before VAT','Καθαρό προ ΦΠΑ')}:</strong> {money(detail.net_subtotal_minor,detail.currency||'EUR',language)}</p>}
    {detail.customer_note&&<p><strong>{L('Your note','Η σημείωσή σας')}:</strong> {detail.customer_note}</p>}
    {shopOrderAddressLines(detail.shipping_address).length>0&&<div className="shop-customer-order-address"><h3>{L('Shipping address','Διεύθυνση αποστολής')}</h3><address>{shopOrderAddressLines(detail.shipping_address).map((line:string,index:number)=><span key={`${line}-${index}`}>{line}</span>)}</address></div>}
    {!detail.is_sales_order&&<ShipmentPanel order={detail} customerMode/>}
   </div>}
  </Modal>
 </>;
}
