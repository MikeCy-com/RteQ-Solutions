import React,{useState} from 'react';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Button,Field,Modal} from '../Elements';
import {InlineError} from '../InlineError';
import {shopLabel} from './ShopLabels';
import './suppliers.css';

export default function InventoryReceiptDialog({row,locationId,locationName,onClose,onSaved}:{row:any;locationId:string;locationName:string;onClose:()=>void;onSaved:()=>void}){
 const{user,language}=useApp(),L=(key:string)=>shopLabel(key,language),text=(en:string,el:string)=>language==='el'?el:en;
 const canReceive=user.permissions.includes('shop.inventory.adjust'),canLink=canReceive&&user.permissions.includes('shop.suppliers.view');
 const[requestKey]=useState(()=>crypto.randomUUID()),[quantity,setQuantity]=useState('1'),[reference,setReference]=useState(''),[reason,setReason]=useState('');
 const[selected,setSelected]=useState<any>(null),[options,setOptions]=useState<any>({items:[],total:0}),[query,setQuery]=useState(''),[page,setPage]=useState(1),[version,setVersion]=useState(0);
 const[busy,setBusy]=useState(false),[loading,setLoading]=useState(false),[failure,setFailure]=useState<any>(null),[optionsFailure,setOptionsFailure]=useState<any>(null);
 useResourceEffect(()=>{
  if(!canLink)return;
  let active=true;setLoading(true);setOptionsFailure(null);
  const params=new URLSearchParams({product_id:row.product_id,q:query,page:String(page),page_size:'25'});
  if(row.variant_id)params.set('variant_id',row.variant_id);
  api('/shop/management/inventory/supplier-options?'+params).then(value=>{if(active)setOptions(value);}).catch(error=>{if(active)setOptionsFailure(error);}).finally(()=>{if(active)setLoading(false);});
  return()=>{active=false;};
 },[canLink,row.product_id,row.variant_id,query,page,version]);
 const submit=async(event:React.FormEvent)=>{
  event.preventDefault();setBusy(true);setFailure(null);
  try{
   const payload:any={product_id:row.product_id,variant_id:row.variant_id,location_id:locationId,
    quantity:Number(quantity),revision:row.revision,reference:reference.trim()||null,reason};
   if(canLink&&selected)Object.assign(payload,{supplier_product_id:selected.id,
    supplier_product_revision:selected.supplier_product_revision,supplier_revision:selected.supplier_revision});
   await api('/shop/management/inventory/receipts','POST',payload,{'Idempotency-Key':requestKey});onSaved();
  }catch(error){setFailure(error);}finally{setBusy(false);}
 };
 const label=(item:any)=>`${item.company_name} · ${item.supplier_code} · ${item.supplier_sku}`;
 const choices=selected&&!options.items.some((item:any)=>item.id===selected.id)?[selected,...options.items]:options.items;
 if(!canReceive)return null;
 return <Modal open onClose={()=>!busy&&onClose()} title={L('receive_stock')}>
  <p><strong>{row.name}</strong> · {row.sku}</p><p>{L('inventory_location')}: {locationName} · {L('on_hand')}: {row.on_hand} · {L('available')}: {row.available}</p>
  <form onSubmit={submit} data-testid="shop-stock-receipt-form"><InlineError error={failure} id="shop-stock-receipt-error"/>
   <Field label={L('receipt_quantity')}><input data-testid="shop-stock-receipt-quantity" type="number" required min="1" max="1000000" step="1" disabled={busy} value={quantity} onChange={event=>setQuantity(event.target.value)}/></Field>
   {canLink&&<fieldset className="inventory-receipt-supplier" disabled={busy}><legend>{text('Supplier reference (optional)','Αναφορά προμηθευτή (προαιρετική)')}</legend>
    <Field label={text('Find supplier or supplier SKU','Εύρεση προμηθευτή ή κωδικού προμηθευτή')}><input data-testid="shop-stock-receipt-supplier-search" maxLength={100} value={query} onChange={event=>{setQuery(event.target.value);setPage(1);}}/></Field>
    <InlineError error={optionsFailure} id="shop-stock-supplier-options-error"/>
    {optionsFailure&&<Button variant="secondary small" type="button" onClick={()=>setVersion(value=>value+1)}>{text('Reload supplier references','Επαναφόρτωση αναφορών προμηθευτή')}</Button>}
    <Field label={text('Supplier item','Είδος προμηθευτή')}><select data-testid="shop-stock-receipt-supplier" disabled={loading||busy} value={selected?.id||''} onChange={event=>setSelected(choices.find((item:any)=>item.id===event.target.value)||null)}><option value="">{text('Manual receipt without a supplier link','Χειροκίνητη παραλαβή χωρίς σύνδεση προμηθευτή')}</option>{choices.map((item:any)=><option key={item.id} value={item.id}>{label(item)}</option>)}</select></Field>
    {loading?<p role="status">{text('Loading matching supplier items…','Φόρτωση αντίστοιχων ειδών προμηθευτή…')}</p>:<p className="muted">{text('Only active supplier items for this exact product and variant are listed.','Εμφανίζονται μόνο ενεργά είδη προμηθευτή για το συγκεκριμένο προϊόν και παραλλαγή.')}</p>}
    {options.total>25&&<div className="supplier-pagination"><Button type="button" variant="secondary small" disabled={page===1||loading} onClick={()=>setPage(value=>value-1)}>{text('Previous suppliers','Προηγούμενοι προμηθευτές')}</Button><span>{page} / {Math.ceil(options.total/25)}</span><Button type="button" variant="secondary small" disabled={page*25>=options.total||loading} onClick={()=>setPage(value=>value+1)}>{text('Next suppliers','Επόμενοι προμηθευτές')}</Button></div>}
    {selected&&<p data-testid="shop-stock-receipt-supplier-confirmation"><strong>{text('Selected supplier','Επιλεγμένος προμηθευτής')}:</strong> {label(selected)} <Button type="button" variant="secondary small" onClick={()=>{setSelected(null);setVersion(value=>value+1);}}>{text('Clear selection','Εκκαθάριση επιλογής')}</Button></p>}
   </fieldset>}
   <Field label={text('Delivery note / reference (optional)','Δελτίο παράδοσης / αναφορά (προαιρετικά)')}><input data-testid="shop-stock-receipt-reference" disabled={busy} maxLength={120} value={reference} onChange={event=>setReference(event.target.value)}/></Field>
   <Field label={L('stock_reason')}><textarea data-testid="shop-stock-receipt-reason" required disabled={busy} minLength={5} maxLength={500} value={reason} onChange={event=>setReason(event.target.value)}/></Field>
   <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={onClose}>{text('Cancel','Ακύρωση')}</Button><Button data-testid="shop-stock-receipt-confirm" disabled={busy||!Number.isInteger(Number(quantity))||Number(quantity)<1||reason.trim().length<5}>{busy?text('Saving receipt…','Αποθήκευση παραλαβής…'):L('receive_stock')}</Button></div>
  </form>
 </Modal>;
}
