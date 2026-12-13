import EuroInput from '../EuroInput';
import {useEditConfirmation} from '../EditConfirmation';
import React,{useState} from 'react';
import {Pencil,Plus,Truck} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {Button,Field,Modal} from '../Elements';
import {shopLabel} from './ShopLabels';
import {toShippingMethodPayload} from '../../shop-shipping-methods';
import './shipping-methods.css';

type ShippingMethod={id:string;code:string;name_en:string;name_el:string;carrier:string;service_level:string;countries:string[];tracking_url_template:string;enabled:boolean;flat_rate_minor?:number|null;free_shipping_from_minor?:number|null;rate_currency?:string};
type FormState={id:string|null;code:string;name_en:string;name_el:string;carrier:string;service_level:string;countries_text:string;tracking_url_template:string;enabled:boolean;flat_rate_text:string;free_shipping_text:string;rate_currency:string};
const blank=():FormState=>({id:null,code:'',name_en:'',name_el:'',carrier:'',service_level:'',countries_text:'CY',tracking_url_template:'',enabled:false,flat_rate_text:'',free_shipping_text:'',rate_currency:'EUR'});

export default function ShippingMethodsPanel({revision,methods,onSaved,disabled=false}:{revision:number;methods:ShippingMethod[];onSaved:(settings:any)=>void;disabled?:boolean}){
 const confirmation=useEditConfirmation();
 const{language,error}=useApp();const L=(key:string)=>shopLabel(key,language);const[open,setOpen]=useState(false),[form,setForm]=useState<FormState>(blank()),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const edit=(method?:ShippingMethod)=>{setForm(method?{...method,countries_text:method.countries.join(', '),flat_rate_text:method.flat_rate_minor==null?'':String(method.flat_rate_minor),free_shipping_text:method.free_shipping_from_minor==null?'':String(method.free_shipping_from_minor),rate_currency:method.rate_currency||'EUR'}:blank());setReason('');setOpen(true);};
 const save=async(e:React.FormEvent)=>{e.preventDefault();if(busy||disabled)return;setBusy(true);try{
  const payload=toShippingMethodPayload(form);const next=form.id?methods.map(method=>method.id===form.id?payload as ShippingMethod:method):[...methods,payload as ShippingMethod];
  if(!await confirmation.ask('save',form.code+' · '+(language==='el'?form.name_el:form.name_en),revision))return;
  const updated=await api('/shop/management/settings/shipping-methods','PUT',{revision,methods:next,reason:confirmation.note(reason,'save','shipping method',revision)});onSaved(updated);setOpen(false);toast.success('Saved / Αποθηκεύτηκε');
 }catch(e){error(e);}finally{setBusy(false);}};
 return <section className="shop-shipping-methods" data-testid="shop-shipping-methods">
  <div className="c360-section-top"><h3>{L('shipping_methods')}</h3><Button type="button" data-testid="shop-shipping-add" disabled={disabled||busy} onClick={()=>edit()}><Plus size={15}/>{L('new_shipping_method')}</Button></div>
  <p className="c360-gate" data-testid="shop-shipping-gate">{L('shipping_config_notice')}</p>
  {methods.length?<div className="table-wrap"><table><thead><tr>{['shipping_code','shipping_method','carrier','service_level','destination_countries','status','actions'].map(key=><th key={key}>{L(key)}</th>)}</tr></thead><tbody>{methods.map(method=><tr key={method.id} data-testid={`shop-shipping-method-${method.id}`}><td className="mono">{method.code}</td><td>{language==='el'?method.name_el:method.name_en}</td><td>{method.carrier}</td><td>{method.service_level}</td><td>{method.countries.join(', ')}</td><td>{L(method.enabled?'enabled':'disabled')}</td><td><Button type="button" variant="secondary small" data-testid={`shop-shipping-edit-${method.id}`} disabled={disabled||busy} onClick={()=>edit(method)}><Pencil size={14}/>{L('edit_shipping_method')}</Button></td></tr>)}</tbody></table></div>:<p className="c360-empty" data-testid="shop-shipping-empty">{L('no_shipping_methods')}</p>}
  <Modal open={open} onClose={()=>setOpen(false)} title={L(form.id?'edit_shipping_method':'new_shipping_method')}><form onSubmit={save}>
   <div className="shop-shipping-form-grid"><Field label={L('shipping_code')}><input data-testid="shop-shipping-code" required pattern="[a-z0-9][a-z0-9_-]{1,31}" maxLength={32} value={form.code} onChange={e=>setForm({...form,code:e.target.value})}/></Field><Field label={L('carrier')}><input data-testid="shop-shipping-carrier" required maxLength={80} value={form.carrier} onChange={e=>setForm({...form,carrier:e.target.value})}/></Field><Field label={L('shipping_name_en')}><input data-testid="shop-shipping-name-en" required maxLength={100} value={form.name_en} onChange={e=>setForm({...form,name_en:e.target.value})}/></Field><Field label={L('shipping_name_el')}><input data-testid="shop-shipping-name-el" required maxLength={100} value={form.name_el} onChange={e=>setForm({...form,name_el:e.target.value})}/></Field><Field label={L('service_level')}><input data-testid="shop-shipping-service-level" required maxLength={80} value={form.service_level} onChange={e=>setForm({...form,service_level:e.target.value})}/></Field><Field label={L('destination_countries')}><input data-testid="shop-shipping-countries" required placeholder="CY, GR" value={form.countries_text} onChange={e=>setForm({...form,countries_text:e.target.value})}/></Field><Field label={L('tracking_url_template')}><input data-testid="shop-shipping-tracking-template" type="text" inputMode="url" placeholder="https://carrier.example/track/{tracking_number}" maxLength={500} value={form.tracking_url_template} onChange={e=>setForm({...form,tracking_url_template:e.target.value})}/></Field></div>
   <div className="shop-shipping-form-grid"><Field label={language==='el'?'Σταθερή χρέωση (€)':'Flat shipping charge (€)'}><EuroInput maxMinor={99999999} currency={form.rate_currency} data-testid="shop-shipping-rate" value={form.flat_rate_text} onMinor={digits=>setForm({...form,flat_rate_text:digits})} placeholder={language==='el'?'Κενό = μη καθορισμένη' : 'Blank = unconfigured'}/></Field><Field label={language==='el'?'Δωρεάν αποστολή από (€)':'Free shipping from (€)'}><EuroInput maxMinor={9999999999} currency={form.rate_currency} data-testid="shop-shipping-free-threshold" value={form.free_shipping_text} onMinor={digits=>setForm({...form,free_shipping_text:digits})}/></Field><Field label={language==='el'?'Νόμισμα':'Currency'}><input required pattern="[A-Z]{3}" maxLength={3} value={form.rate_currency} onChange={e=>setForm({...form,rate_currency:e.target.value.toUpperCase()})}/></Field></div>
   <label className="checkbox-label"><input data-testid="shop-shipping-enabled" type="checkbox" checked={form.enabled} onChange={e=>setForm({...form,enabled:e.target.checked})}/>{L('enabled')}</label>
   {!confirmation.quick&&<Field label={L('reason')}><textarea data-testid="shop-shipping-reason" required minLength={5} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field>}
   <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setOpen(false)}>{L('cancel')}</Button><Button type="submit" disabled={busy||disabled}><Truck size={15}/>{L('save_shipping_method')}</Button></div>
  </form>{confirmation.dialog}</Modal>
 </section>;
}
