import React,{useState} from 'react';
import {useSearchParams} from 'react-router-dom';
import {History,Plus,Search,RotateCw} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Button,Field,Modal} from '../Elements';
import {shopLabel} from './ShopLabels';

export const InventoryPanel=()=>{
 const{language,error,user}=useApp();const L=(key:string)=>shopLabel(key,language);
 const[params,setParams]=useSearchParams();const status=params.get('status')||'';
 const[data,setData]=useState<any>(null),[q,setQ]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState<any>(null),[history,setHistory]=useState<any>(null),[delta,setDelta]=useState('1'),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const refresh=()=>{const filters=new URLSearchParams({q,page:String(page),page_size:'25'});if(status)filters.set('status',status);return api('/shop/management/inventory?'+filters).then(setData).catch(error);};
 useResourceEffect(()=>{refresh();},[q,page,status]);
 const adjust=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setBusy(true);try{await api('/shop/management/inventory/adjustments','POST',{product_id:selected.product_id,variant_id:selected.variant_id,quantity_delta:Number(delta),revision:selected.revision,reason},{'Idempotency-Key':crypto.randomUUID()});toast.success(language==='el'?'Αποθηκεύτηκε':'Stock adjustment saved');setSelected(null);setReason('');setDelta('1');await refresh();}catch(e){error(e);}finally{setBusy(false);}};
 const totalPages=Math.max(1,Math.ceil((data?.total_items??data?.total_products??0)/(data?.page_size||25)));
 return <section data-testid="shop-inventory-panel">
  <div className="c360-section-top"><div><h2>{L('inventory')}</h2><p>{L('stock_notice')}</p></div><div className="shop-inventory-filters"><label>{language==='el'?'Κατάσταση':'Stock status'}<select data-testid="shop-inventory-status" value={status} onChange={e=>{setParams(e.target.value?{status:e.target.value}:{});setPage(1);}}><option value="">{L('all')}</option><option value="in_stock">{L('in_stock')}</option><option value="low_stock">{L('low_stock')}</option><option value="out_of_stock">{L('out_of_stock')}</option></select></label><label className="catalog-search"><Search size={17}/><input data-testid="shop-inventory-search" value={q} onChange={e=>{setQ(e.target.value);setPage(1);}} placeholder={language==='el'?'Αναζήτηση προϊόντος ή SKU':'Search product or SKU'} aria-label={language==='el'?'Αναζήτηση αποθέματος':'Search inventory'}/></label></div></div>
  {!data?<p>…</p>:data.items.length?<div className="table-wrap"><table><thead><tr>{['products','on_hand','reserved','available','status','actions'].map(k=><th key={k}>{k==='status'?(language==='el'?'Κατάσταση':'Status'):L(k)}</th>)}</tr></thead><tbody>{data.items.map((row:any)=><tr key={row.stock_key} data-testid={`shop-stock-${row.stock_key}`}><td><strong>{row.name}</strong><small>{row.sku}</small></td><td>{row.on_hand}</td><td>{row.reserved}</td><td>{row.available}</td><td><span className={'shop-availability '+row.status}>{L(row.status)}</span></td><td className="shop-inventory-actions">{user.permissions.includes('shop.inventory.adjust')&&<Button variant="secondary small" data-testid={`shop-stock-adjust-${row.stock_key}`} onClick={()=>{setSelected(row);setDelta('1');setReason('');}}><Plus size={14}/>{L('adjust_stock')}</Button>}<Button variant="secondary small" data-testid={`shop-stock-history-${row.stock_key}`} onClick={()=>setHistory(row)}><History size={14}/>{L('history')}</Button></td></tr>)}</tbody></table><div className="shop-pagination"><span>{language==='el'?`Σελίδα ${page} από ${totalPages}`:`Page ${page} of ${totalPages}`}</span><Button variant="secondary small" data-testid="shop-inventory-prev" disabled={page<=1} onClick={()=>setPage(page-1)}>{language==='el'?'Προηγούμενο':'Previous'}</Button><Button variant="secondary small" data-testid="shop-inventory-next" disabled={page>=totalPages} onClick={()=>setPage(page+1)}>{language==='el'?'Επόμενο':'Next'}</Button></div></div>:<p className="c360-empty" data-testid="shop-inventory-empty">{language==='el'?'Δεν υπάρχουν προϊόντα με ενεργή παρακολούθηση αποθέματος.':'No products have stock tracking enabled.'}</p>}
  <Modal open={!!selected} onClose={()=>{setSelected(null);setReason('');}} title={L('adjust_stock')}>
   {selected&&<><p><strong>{selected.name}</strong> · {selected.sku}</p><p>{L('on_hand')}: {selected.on_hand} · {L('available')}: {selected.available}</p><form onSubmit={adjust}><Field label={L('quantity_change')}><input data-testid="shop-stock-delta" type="number" required min="-1000000" max="1000000" step="1" value={delta} onChange={e=>setDelta(e.target.value)}/></Field><Field label={L('stock_reason')}><textarea data-testid="shop-stock-reason" required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field><div className="form-actions"><Button type="button" variant="secondary" onClick={()=>setSelected(null)}>{language==='el'?'Ακύρωση':'Cancel'}</Button><Button data-testid="shop-stock-adjust-confirm" disabled={busy||!Number(delta)||reason.trim().length<5}><RotateCw size={15}/>{language==='el'?'Καταχώριση':'Save adjustment'}</Button></div></form></>}
  </Modal>
  {history&&<InventoryHistory row={history} onClose={()=>setHistory(null)}/>}
 </section>;
};

const InventoryHistory=({row,onClose}:{row:any,onClose:()=>void})=>{
 const{language,error}=useApp();const[items,setItems]=useState<any[]>([]);
 useResourceEffect(()=>{const params=new URLSearchParams({product_id:row.product_id,limit:'100'});if(row.variant_id)params.set('variant_id',row.variant_id);api('/shop/management/inventory/movements?'+params).then(setItems).catch(error);},[row.stock_key]);
 return <Modal open onClose={onClose} title={`${shopLabel('stock_history',language)} · ${row.sku}`}><div className="c360-record-list" data-testid="shop-stock-movement-list">{items.length?items.map((item:any)=><article className="c360-record" key={item.id} data-testid={`shop-stock-movement-${item.id}`}><strong>{item.quantity_delta>0?'+':''}{item.quantity_delta} · {item.quantity_before} → {item.quantity_after}</strong><p>{item.reason}</p><small>{item.actor_user_id} · {new Date(item.created_at).toLocaleString(language==='el'?'el-GR':'en-IE')}</small></article>):<p className="c360-empty">{language==='el'?'Δεν υπάρχει ιστορικό αποθέματος.':'No stock movements yet.'}</p>}</div></Modal>;
};
