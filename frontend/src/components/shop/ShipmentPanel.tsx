import React,{useState} from 'react';
import {ArrowUpRight,PackageCheck,Truck} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Badge,Button,DateText,Empty,Field,Notice} from '../Elements';
import {NEXT_SHIPMENT_STATES,remainingShipmentQuantities,safeTrackingHref,shipmentLineKey} from '../../shop-shipments';
import './shipments.css';

type Props={order:any;customerMode?:boolean;canManage?:boolean;onOrderChanged?:(order:any)=>void};

const statusLabel=(status:string,language:string)=>{
 const names:Record<string,[string,string]>={shipped:['Shipped','Απεστάλη'],in_transit:['In transit','Σε μεταφορά'],out_for_delivery:['Out for delivery','Για παράδοση'],delivered:['Delivered','Παραδόθηκε'],exception:['Delivery exception','Πρόβλημα παράδοσης']};
 return names[status]?.[language==='el'?1:0]||status.replaceAll('_',' ');
};
const nextStates=(status:string):string[]=>((NEXT_SHIPMENT_STATES as Record<string,string[]>)[status]||[]);

export default function ShipmentPanel({order,customerMode=false,canManage=false,onOrderChanged}:Props){
 const{language,error}=useApp();
 const L=(en:string,el:string)=>language==='el'?el:en;
 const[shipments,setShipments]=useState<any[]>([]),[methods,setMethods]=useState<any[]>([]),[readiness,setReadiness]=useState<any>(null),[loading,setLoading]=useState(false),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0),[fulfilmentStatus,setFulfilmentStatus]=useState('not_started');
 const[form,setForm]=useState<any>({method_id:'',tracking_number:'',customer_message:'',reason:'',handover_confirmed:false});
 const[quantities,setQuantities]=useState<Record<string,number>>({}),[editingShipment,setEditingShipment]=useState(''),[updates,setUpdates]=useState<Record<string,any>>({});
 const load=async()=>{
  if(!order?.id)return;
  setLoading(true);
  try{
   if(customerMode){setShipments(await api(`/shop/customer/orders/${encodeURIComponent(order.id)}/shipments`));return;}
   const shipmentResult=await api(`/shop/management/orders/${encodeURIComponent(order.id)}/shipments`);
   setShipments(shipmentResult.items||[]);setRevision(Number(shipmentResult.fulfilment_revision)||0);setFulfilmentStatus(shipmentResult.fulfilment_status||'not_started');
   onOrderChanged?.({...order,fulfilment_revision:Number(shipmentResult.fulfilment_revision)||0,fulfilment_status:shipmentResult.fulfilment_status||'not_started'});
   if(canManage){const[gate,shippingMethods]=await Promise.all([api('/shop/management/fulfilment-readiness'),api('/shop/management/shipping-methods')]);setReadiness(gate);setMethods(shippingMethods);}
   else{setReadiness(null);setMethods([]);}
  }catch(e){error(e);}finally{setLoading(false);}
 };
 useResourceEffect(()=>{setShipments([]);setReadiness(null);setMethods([]);void load();},[order?.id,customerMode,canManage]);

 const remaining=remainingShipmentQuantities(order?.items||[],shipments);
 const physicalItems=(order?.items||[]).filter((item:any)=>['physical','accessory'].includes(item.product_type));
 const untypedItems=(order?.items||[]).filter((item:any)=>!item.product_type);
 const availableItems=physicalItems.filter((item:any)=>Number(remaining[shipmentLineKey(item)]||0)>0);
 const canStartShipment=canManage&&readiness?.ready&&order?.payment_status==='paid'&&order?.verified_source==='provider_api'&&order?.shipping_address_verified===true&&!['cancelled','completed'].includes(fulfilmentStatus)&&untypedItems.length===0&&availableItems.length>0&&methods.length>0;
 const chosenCount=Object.values(quantities).some(value=>Number(value)>0);

 const submitShipment=async(event:React.FormEvent)=>{
  event.preventDefault();if(!order)return;
  const items=availableItems.map((item:any)=>({product_id:item.product_id,variant_id:item.variant_id||null,quantity:Number(quantities[shipmentLineKey(item)]||0)})).filter((item:any)=>item.quantity>0);
  if(!items.length)return;
  setBusy(true);
  try{
   await api(`/shop/management/orders/${encodeURIComponent(order.id)}/shipments`,'POST',{
    ...form,items,revision,handover_confirmed:true,
   },{'Idempotency-Key':crypto.randomUUID()});
   setForm({method_id:'',tracking_number:'',customer_message:'',reason:'',handover_confirmed:false});setQuantities({});setEditingShipment('');
   toast.success(L('Shipment tracking recorded.','Η αποστολή καταχωρήθηκε.'));await load();
  }catch(e){error(e);}finally{setBusy(false);}
 };

 const submitUpdate=async(event:React.FormEvent,shipment:any)=>{
  event.preventDefault();const update=updates[shipment.id]||{};
  setBusy(true);
  try{
   await api(`/shop/management/orders/${encodeURIComponent(order.id)}/shipments/${encodeURIComponent(shipment.id)}/status`,'POST',{
    status:update.status,revision:shipment.revision,customer_message:update.customer_message||'',reason:update.reason||'',
   });
   setEditingShipment('');toast.success(L('Tracking status updated.','Η κατάσταση αποστολής ενημερώθηκε.'));await load();
  }catch(e){error(e);}finally{setBusy(false);}
 };

 return <section className="shop-shipment-panel" data-testid="shop-shipment-panel">
  <div className="shop-shipment-heading"><h3><Truck size={17}/>{L('Shipments and tracking','Αποστολές και παρακολούθηση')}</h3>{loading&&<small>{L('Loading…','Φόρτωση…')}</small>}</div>
  {shipments.length?<div className="shop-shipment-list">{shipments.map((shipment:any)=><article className="shop-shipment-card" key={shipment.id} data-testid={`shop-shipment-${shipment.id}`}>
   <div className="shop-shipment-card-heading"><div><strong>{shipment.carrier} · {shipment.service_level}</strong><small>{shipment.shipment_no||shipment.method_code} · {shipment.destination_country}</small></div><Badge value={shipment.status}/></div>
   <dl className="shop-shipment-facts"><div><dt>{L('Tracking number','Αριθμός παρακολούθησης')}</dt><dd>{shipment.tracking_number}</dd></div><div><dt>{L('Created','Δημιουργήθηκε')}</dt><dd><DateText value={shipment.created_at}/></dd></div></dl>
   {safeTrackingHref(shipment.tracking_url)&&<a className="shop-shipment-track-link" href={safeTrackingHref(shipment.tracking_url)} target="_blank" rel="noreferrer">{L('Track with carrier','Παρακολούθηση στον μεταφορέα')}<ArrowUpRight size={14}/></a>}
   <ul className="shop-shipment-lines">{(shipment.items||[]).map((item:any,index:number)=><li key={`${shipment.id}-${index}`}><span>{item.title||item.sku||item.product_id}</span><strong>× {item.quantity}</strong></li>)}</ul>
   <ol className="shop-shipment-history">{(shipment.status_history||[]).map((event:any,index:number)=><li key={`${shipment.id}-${index}`}><span className="shop-shipment-history-dot"/><div><strong>{statusLabel(event.status,language)}</strong><small><DateText value={event.occurred_at}/></small>{event.customer_message&&<p>{event.customer_message}</p>}</div></li>)}</ol>
   {!customerMode&&canManage&&readiness?.ready&&nextStates(shipment.status).length>0&&(editingShipment===shipment.id?<form className="shop-shipment-update-form" onSubmit={event=>submitUpdate(event,shipment)}>
    <Field label={L('New status','Νέα κατάσταση')}><select required data-testid={`shipment-status-${shipment.id}`} value={updates[shipment.id]?.status||''} onChange={event=>setUpdates({...updates,[shipment.id]:{...updates[shipment.id],status:event.target.value}})}><option value="">—</option>{nextStates(shipment.status).map((status:string)=><option key={status} value={status}>{statusLabel(status,language)}</option>)}</select></Field>
    <Field label={L('Customer-visible update','Ενημέρωση πελάτη')}><textarea maxLength={500} required={updates[shipment.id]?.status==='exception'} data-testid={`shipment-customer-message-${shipment.id}`} value={updates[shipment.id]?.customer_message||''} onChange={event=>setUpdates({...updates,[shipment.id]:{...updates[shipment.id],customer_message:event.target.value}})}/></Field>
    <Field label={L('Internal reason','Εσωτερικός λόγος')}><textarea required minLength={5} maxLength={1000} data-testid={`shipment-reason-${shipment.id}`} value={updates[shipment.id]?.reason||''} onChange={event=>setUpdates({...updates,[shipment.id]:{...updates[shipment.id],reason:event.target.value}})}/></Field>
    <div className="shop-shipment-actions"><Button type="button" variant="secondary" onClick={()=>setEditingShipment('')}>{L('Cancel','Ακύρωση')}</Button><Button data-testid={`shipment-update-save-${shipment.id}`} disabled={busy||!updates[shipment.id]?.status||String(updates[shipment.id]?.reason||'').trim().length<5}>{L('Update tracking','Ενημέρωση παρακολούθησης')}</Button></div>
   </form>:<Button variant="secondary small" data-testid={`shipment-update-open-${shipment.id}`} onClick={()=>{setEditingShipment(shipment.id);setUpdates({...updates,[shipment.id]:{status:nextStates(shipment.status)[0]||'',customer_message:'',reason:''}});}}>{L('Update tracking status','Ενημέρωση κατάστασης')}</Button>)}
  </article>)}</div>:<Empty title={L('No shipments recorded yet','Δεν έχουν καταχωρηθεί αποστολές')}/>}
  {!customerMode&&canManage&&<div className="shop-shipment-create">
   <h4><PackageCheck size={16}/>{L('Record carrier hand-off','Καταχώρηση παράδοσης στον μεταφορέα')}</h4>
   {readiness&&!readiness.ready&&<Notice>{L('Shipment actions are disabled until required finance, tax, lawful-catalogue and fulfilment approvals are recorded. Missing: ','Οι ενέργειες αποστολής είναι απενεργοποιημένες μέχρι να εγκριθούν τα οικονομικά, ο φόρος, ο νόμιμος κατάλογος και η εκτέλεση. Εκκρεμούν: ')}{(readiness.missing||[]).join(', ')}</Notice>}
   {order?.payment_status!=='paid'&&<p className="shop-shipment-gate">{L('Only fully paid orders can be shipped.','Μόνο πλήρως πληρωμένες παραγγελίες μπορούν να αποσταλούν.')}</p>}
   {order?.payment_status==='paid'&&order?.verified_source!=='provider_api'&&<p className="shop-shipment-gate">{L('Payment must be provider-verified before shipment.','Η πληρωμή πρέπει να επιβεβαιωθεί από τον πάροχο πριν από την αποστολή.')}</p>}
   {physicalItems.length>0&&order?.payment_status==='paid'&&order?.shipping_address_verified!==true&&<p className="shop-shipment-gate" data-testid="shipment-address-gate">{L('A verified shipping address from checkout is required before shipment.','Απαιτείται επαληθευμένη διεύθυνση αποστολής από το ταμείο πριν από την αποστολή.')}</p>}
   {!physicalItems.length&&<p className="shop-shipment-gate">{L('This order has no physical products or accessories to ship.','Η παραγγελία δεν περιέχει φυσικά προϊόντα ή αξεσουάρ προς αποστολή.')}</p>}
   {untypedItems.length>0&&<p className="shop-shipment-gate">{L('A historical order line lacks a verified product type. Review it before shipping.','Μια παλιά γραμμή παραγγελίας δεν έχει επαληθευμένο τύπο προϊόντος. Ελέγξτε την πριν από την αποστολή.')}</p>}
   {canStartShipment&&<form className="shop-shipment-create-form" onSubmit={submitShipment}>
    <Field label={L('Shipping method','Μέθοδος αποστολής')}><select required data-testid="shipment-method" value={form.method_id} onChange={event=>setForm({...form,method_id:event.target.value})}><option value="">—</option>{methods.map(method=><option key={method.id} value={method.id}>{method[language==='el'?'name_el':'name_en']} · {method.carrier}</option>)}</select></Field>
    <Field label={L('Tracking number','Αριθμός παρακολούθησης')}><input required maxLength={120} data-testid="shipment-tracking-number" value={form.tracking_number} onChange={event=>setForm({...form,tracking_number:event.target.value})}/></Field>
    <fieldset className="shop-shipment-quantities"><legend>{L('Items in this shipment','Είδη σε αυτή την αποστολή')}</legend>{availableItems.map((item:any)=><Field key={shipmentLineKey(item)} label={`${item.title||item.sku||item.product_id} · ${L('remaining','διαθέσιμα')}: ${remaining[shipmentLineKey(item)]}`}><input type="number" min={0} max={remaining[shipmentLineKey(item)]} step={1} data-testid={`shipment-quantity-${shipmentLineKey(item)}`} value={quantities[shipmentLineKey(item)]||0} onChange={event=>setQuantities({...quantities,[shipmentLineKey(item)]:Math.max(0,Math.min(Number(remaining[shipmentLineKey(item)]),Number(event.target.value||0)))})}/></Field>)}</fieldset>
    <Field label={L('Message to customer (optional)','Μήνυμα προς τον πελάτη (προαιρετικό)')}><textarea maxLength={500} data-testid="shipment-customer-message" value={form.customer_message} onChange={event=>setForm({...form,customer_message:event.target.value})}/></Field>
    <Field label={L('Internal reason','Εσωτερικός λόγος')}><textarea required minLength={5} maxLength={1000} data-testid="shipment-create-reason" value={form.reason} onChange={event=>setForm({...form,reason:event.target.value})}/></Field>
    <label className="shop-shipment-handover"><input type="checkbox" required data-testid="shipment-handover-confirmed" checked={form.handover_confirmed} onChange={event=>setForm({...form,handover_confirmed:event.target.checked})}/>{L('I confirm the carrier has received these items.','Επιβεβαιώνω ότι ο μεταφορέας παρέλαβε αυτά τα είδη.')}</label>
    <Button data-testid="shipment-create" disabled={busy||!form.method_id||!form.tracking_number.trim()||String(form.reason).trim().length<5||!chosenCount||!form.handover_confirmed}>{L('Save shipment tracking','Αποθήκευση στοιχείων αποστολής')}</Button>
   </form>}
   {!readiness?.ready&&readiness?.ready!==false&&<p className="shop-shipment-gate">{L('Checking fulfilment readiness…','Έλεγχος ετοιμότητας αποστολής…')}</p>}
   {readiness?.ready&&methods.length===0&&<p className="shop-shipment-gate">{L('No enabled shipping methods are configured.','Δεν έχουν ρυθμιστεί ενεργές μέθοδοι αποστολής.')}</p>}
  </div>}
 </section>;
}

