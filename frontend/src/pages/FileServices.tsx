import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {useLocation,Link,useParams} from 'react-router-dom';
import {Plus,ArrowUpRight,ArrowLeft,Upload,FileText,LockKeyhole,Trash2,Download} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api,API,uploadFile,download} from '../api';
import {PageHeading,Button,Tabs,Modal,Field,FormActions,Badge,Empty,DateText,Notice} from '../components/Elements';
import TuningVehicleDatabase from './TuningVehicleDatabase';
import '../file-services-fields.css';
export default function FileServices(){const{t,error,user,local}=useApp();const portal=useLocation().pathname.startsWith('/portal');const[tab,setTab]=useState('orders'),[orders,setOrders]=useState<any[]>([]),[services,setServices]=useState<any[]>([]),[customers,setCustomers]=useState<any[]>([]),[editing,setEditing]=useState<any>(null),[orderOpen,setOrderOpen]=useState(false),[busy,setBusy]=useState(false);const[f,setF]=useState<any>({customer_id:'',service_ids:[],vehicle:'',ecu:'',notes:'',answers:{}});const load=()=>Promise.all([api('/file-orders').then(setOrders),api('/file-services').then(setServices)]).catch(error);useResourceEffect(()=>{load();if(!portal)api('/customers').then(setCustomers).catch(error);},[portal,user.id]);const closeOrder=()=>{const dirty=!!(f.customer_id||f.service_ids.length||f.vehicle||f.ecu||f.notes||Object.keys(f.answers||{}).length);if(dirty&&!window.confirm(t('discard_changes_confirm')))return;setOrderOpen(false);setF({customer_id:'',service_ids:[],vehicle:'',ecu:'',notes:'',answers:{}});};return <><PageHeading title={t('files')} subtitle={t('files_subtitle')} action={<Button data-testid="new-file-order" onClick={()=>setOrderOpen(true)}><Plus size={17}/>{t('new_order')}</Button>}/>{!portal&&<Tabs items={['orders','catalog',...(user.permissions?.includes('tuning.catalog.read')?['vehicles']:[])].map(x=>({id:x,label:x==='vehicles'?t('vehicle_database'):t(x)}))} value={tab} onChange={setTab}/>}{tab==='vehicles'?<TuningVehicleDatabase/>:tab==='orders'?orders.length?<div className="table-wrap"><table><thead><tr>{['reference','customer','vehicles','tokens','status','date','actions'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{orders.map(o=><tr key={o.id} data-testid={`file-order-${o.id}`}><td><Link data-testid={`open-file-order-${o.id}`} className="text-link mono" to={portal?`/portal/files/${o.id}`:user.permissions?.includes('tuning.orders.read')?`/workspace/tuning/${o.id}`:`/workspace/files/${o.id}`}>{o.order_no}</Link></td><td>{o.customer_name}</td><td>{o.vehicle}</td><td>{o.token_total}</td><td><Badge value={o.status}/></td><td><DateText value={o.created_at}/></td><td><ArrowUpRight size={17}/></td></tr>)}</tbody></table></div>:<Empty/>:<><div className="table-toolbar"><span data-testid="service-count">{services.length} {t('services').toLowerCase()}</span><Button data-testid="new-service" onClick={()=>setEditing({name:{en:'',el:''},description:{en:'',el:''},token_price:0,category:'Diagnostics',status:'draft',requires_file:true,fields:[]})}><Plus size={17}/>{t('new_service')}</Button></div>{services.length?<div className="record-grid">{services.map(s=><article className="service-definition" key={s.id} data-testid={`service-definition-${s.id}`}><div><span>{s.category}</span><Badge value={s.status}/></div><h3>{local(s.name)}</h3><p>{local(s.description)}</p><footer><strong>{s.token_price} <small>{t('tokens')}</small></strong><Button variant="secondary small" data-testid={`edit-service-${s.id}`} onClick={()=>setEditing(s)}>{t('edit')}<ArrowUpRight size={15}/></Button></footer></article>)}</div>:<Empty/>}</>}
 {editing&&<ServiceEditor initial={editing} onClose={()=>setEditing(null)} onSaved={load}/>}<Modal open={orderOpen} onClose={closeOrder} title={t('new_order')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api('/file-orders','POST',{...f,customer_id:portal?null:f.customer_id});toast.success(t('created'));setOrderOpen(false);setF({customer_id:'',service_ids:[],vehicle:'',ecu:'',notes:'',answers:{}});load();}catch(e){error(e);}finally{setBusy(false);}}}>{!portal&&<Field label={t('customer')}><select data-testid="file-order-customer" required value={f.customer_id} onChange={e=>setF({...f,customer_id:e.target.value})}><option value="">—</option>{customers.map(c=><option key={c.id} value={c.id}>{c.business_name}</option>)}</select></Field>}<div className="form-grid"><Field label={t('vehicles')}><input data-testid="file-order-vehicle" required minLength={2} value={f.vehicle} onChange={e=>setF({...f,vehicle:e.target.value})}/></Field><Field label="ECU / TCU"><input data-testid="file-order-ecu" value={f.ecu} onChange={e=>setF({...f,ecu:e.target.value})}/></Field></div><Field label={t('services')}><div className="service-checks">{services.filter(s=>s.status==='active').map(s=><label key={s.id}><input type="checkbox" data-testid={`order-service-${s.id}`} checked={f.service_ids.includes(s.id)} onChange={e=>{const service_ids=e.target.checked?[...f.service_ids,s.id]:f.service_ids.filter((x:string)=>x!==s.id);const answers={...f.answers};if(!e.target.checked)for(const key of Object.keys(answers))if(key.startsWith(s.id+':'))delete answers[key];setF({...f,service_ids,answers});}}/><span>{local(s.name)}</span><strong>{s.token_price} {t('tokens')}</strong></label>)}{!services.some(s=>s.status==='active')&&<p>{t('no_records')}</p>}</div></Field><DynamicFileFields selectedServices={services.filter(s=>f.service_ids.includes(s.id))} answers={f.answers} onAnswersChange={answers=>setF({...f,answers})} local={local}/><Field label={t('description')}><textarea data-testid="file-order-notes" value={f.notes} onChange={e=>setF({...f,notes:e.target.value})}/></Field><FormActions busy={busy||!f.service_ids.length} onClose={closeOrder}/></form></Modal></>;}
const ServiceEditor=({initial,onClose,onSaved}:{initial:any;onClose:()=>void;onSaved:()=>void})=>{
 const{t,error}=useApp();const[f,setF]=useState(initial),[busy,setBusy]=useState(false);const requestClose=()=>{if(JSON.stringify(f)!==JSON.stringify(initial)&&!window.confirm(t('discard_changes_confirm')))return;onClose();};
 const updateField=(i:number,key:string,value:any)=>{
  const fields=[...f.fields],oldKey=fields[i].key,next={...fields[i]};
  if(value===undefined)delete next[key];else next[key]=value;
  fields[i]=next;
  if(key==='key'&&oldKey!==value)for(let n=i+1;n<fields.length;n++)if(fields[n].show_if?.field_key===oldKey)fields[n]={...fields[n],show_if:{...fields[n].show_if,field_key:value}};
  setF({...f,fields});
 };
 const setType=(i:number,type:string)=>{
  const fields=[...f.fields],field={...fields[i],type};
  if(type==='select')field.options=field.options||[];else delete field.options;
  if(type!=='number'){delete field.min;delete field.max;}
  if(!['text','textarea','email'].includes(type))delete field.max_length;
  fields[i]=field;setF({...f,fields});
 };
 const setLabel=(i:number,lang:'en'|'el',value:string)=>{
  const old=f.fields[i].label,labels=typeof old==='string'?{en:old,el:old}:{en:old?.en||'',el:old?.el||''};
  updateField(i,'label',{...labels,[lang]:value});
 };
 const setConditionParent=(i:number,parentKey:string)=>{
  if(!parentKey){updateField(i,'show_if',undefined);return;}
  const parent=f.fields.slice(0,i).find((field:any)=>field.key===parentKey);
  const equals=parent?.type==='checkbox'?true:parent?.type==='number'?0:parent?.type==='select'?(parent.options?.[0]||''):'';
  updateField(i,'show_if',{field_key:parentKey,equals});
 };
 const removeField=(i:number)=>{
  const removedKey=f.fields[i].key,fields=f.fields.filter((_:any,n:number)=>n!==i).map((field:any)=>{
   if(field.show_if?.field_key!==removedKey)return field;
   const next={...field};delete next.show_if;return next;
  });
  setF({...f,fields});
 };
 const inputTypes=[['text',t('input_text')],['textarea',t('input_long_text')],['number',t('input_number')],['select',t('input_dropdown')],['checkbox',t('input_checkbox')],['email',t('input_email')],['date',t('input_date')]];
 return <Modal open onClose={requestClose} title={t('catalog')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{const keys=['name','description','token_price','category','status','requires_file','fields'];await api('/file-services'+(initial.id?'/'+initial.id:''),initial.id?'PUT':'POST',Object.fromEntries(keys.map(k=>[k,f[k]])));toast.success(t('saved'));onSaved();onClose();}catch(e){error(e);}finally{setBusy(false);}}}>
  <div className="form-grid">
   {['en','el'].map(l=><Field key={l} label={`${t('name')} · ${l.toUpperCase()}`}><input data-testid={`service-name-${l}`} required value={f.name[l]} onChange={e=>setF({...f,name:{...f.name,[l]:e.target.value}})}/></Field>)}
   {['en','el'].map(l=><Field key={l} label={`${t('instructions')} · ${l.toUpperCase()}`}><textarea data-testid={`service-description-${l}`} value={f.description[l]} onChange={e=>setF({...f,description:{...f.description,[l]:e.target.value}})}/></Field>)}
   <Field label={t('token_price')}><input data-testid="service-token-price" type="number" min={0} value={f.token_price} onChange={e=>setF({...f,token_price:Number(e.target.value)})}/></Field>
   <Field label={t('category')}><input data-testid="service-category" required value={f.category} onChange={e=>setF({...f,category:e.target.value})}/></Field>
   <Field label={t('status')}><select data-testid="service-status" value={f.status} onChange={e=>setF({...f,status:e.target.value})}>{['draft','active','inactive'].map(s=><option key={s} value={s}>{t('status.'+s)}</option>)}</select></Field>
   <label className="checkbox-label"><input type="checkbox" data-testid="service-requires-file" checked={f.requires_file} onChange={e=>setF({...f,requires_file:e.target.checked})}/>{t('requires_file')}</label>
  </div>
  <section className="dynamic-fields-editor" data-testid="service-dynamic-fields"><header><h3>{t('required_fields')}</h3><p>{t('conditional_fields_hint')}</p></header>
   {f.fields.map((field:any,i:number)=>{
    const parent=f.fields.slice(0,i).find((candidate:any)=>candidate.key===field.show_if?.field_key);
    const label=(lang:'en'|'el')=>typeof field.label==='string'?field.label:(field.label?.[lang]||'');
    return <article className="dynamic-field-card" key={`${field.key||'field'}-${i}`} data-testid={`service-field-${i}`}>
     <header><strong>{t('field')} {i+1}</strong><button data-testid={`schema-remove-${i}`} type="button" aria-label={t('delete')} onClick={()=>removeField(i)}><Trash2 size={16}/></button></header>
     <div className="form-grid">
      <Field label={t('field_key')}><input required pattern="[a-z][a-z0-9_]{0,39}" data-testid={`schema-key-${i}`} value={field.key||''} onChange={e=>updateField(i,'key',e.target.value)}/></Field>
      <Field label={t('field_type')}><select data-testid={`schema-type-${i}`} value={field.type||'text'} onChange={e=>setType(i,e.target.value)}>{inputTypes.map(([value,label]:any)=><option key={value} value={value}>{label}</option>)}</select></Field>
      <Field label={t('field_label_en')}><input required maxLength={160} data-testid={`schema-label-en-${i}`} value={label('en')} onChange={e=>setLabel(i,'en',e.target.value)}/></Field>
      <Field label={t('field_label_el')}><input required maxLength={160} data-testid={`schema-label-el-${i}`} value={label('el')} onChange={e=>setLabel(i,'el',e.target.value)}/></Field>
      {field.type==='select'&&<Field label={t('field_options')}><textarea required data-testid={`schema-options-${i}`} value={(field.options||[]).join('\n')} onChange={e=>updateField(i,'options',e.target.value.split(/\r?\n/).map((value:string)=>value.trim()).filter(Boolean))}/></Field>}
      {field.type==='number'&&<><Field label={t('field_minimum')}><input type="number" step="any" data-testid={`schema-minimum-${i}`} value={field.min??''} onChange={e=>updateField(i,'min',e.target.value===''?undefined:Number(e.target.value))}/></Field><Field label={t('field_maximum')}><input type="number" step="any" data-testid={`schema-maximum-${i}`} value={field.max??''} onChange={e=>updateField(i,'max',e.target.value===''?undefined:Number(e.target.value))}/></Field></>}
      {['text','textarea','email'].includes(field.type)&&<Field label={t('field_max_length')}><input type="number" min={1} max={5000} data-testid={`schema-max-length-${i}`} value={field.max_length??''} onChange={e=>updateField(i,'max_length',e.target.value===''?undefined:Number(e.target.value))}/></Field>}
      <Field label={t('field_show_when')}><select data-testid={`schema-condition-field-${i}`} value={field.show_if?.field_key||''} onChange={e=>setConditionParent(i,e.target.value)}><option value="">{t('always_show')}</option>{f.fields.slice(0,i).filter((candidate:any)=>candidate.key).map((candidate:any)=><option key={candidate.key} value={candidate.key}>{typeof candidate.label==='string'?candidate.label:(candidate.label?.en||candidate.key)}</option>)}</select></Field>
      {field.show_if&&parent&&<Field label={t('field_equals')}>
       {parent.type==='select'?<select required data-testid={`schema-condition-value-${i}`} value={field.show_if.equals??''} onChange={e=>updateField(i,'show_if',{...field.show_if,equals:e.target.value})}><option value="">—</option>{(parent.options||[]).map((option:string)=><option key={option} value={option}>{option}</option>)}</select>:parent.type==='checkbox'?<select required data-testid={`schema-condition-value-${i}`} value={String(field.show_if.equals)} onChange={e=>updateField(i,'show_if',{...field.show_if,equals:e.target.value==='true'})}><option value="true">{t('yes')}</option><option value="false">{t('no')}</option></select>:<input required type={parent.type==='number'?'number':parent.type==='date'?'date':'text'} step={parent.type==='number'?'any':undefined} data-testid={`schema-condition-value-${i}`} value={field.show_if.equals??''} onChange={e=>updateField(i,'show_if',{...field.show_if,equals:parent.type==='number'?(e.target.value===''?'':Number(e.target.value)):e.target.value})}/>}
      </Field>}
      <label className="checkbox-label"><input data-testid={`schema-required-${i}`} type="checkbox" checked={!!field.required} onChange={e=>updateField(i,'required',e.target.checked)}/>{t('required')}</label>
     </div>
    </article>;
   })}
   <Button data-testid="add-dynamic-field" type="button" variant="secondary small" onClick={()=>setF({...f,fields:[...f.fields,{key:`field_${f.fields.length+1}`,label:{en:'',el:''},type:'text',required:false}]})}><Plus size={15}/>{t('add_field')}</Button>
  </section>
  <FormActions busy={busy} onClose={requestClose}/>
 </form></Modal>;
};

const DynamicFileFields=({selectedServices,answers,onAnswersChange,local}:{selectedServices:any[];answers:Record<string,any>;onAnswersChange:(answers:Record<string,any>)=>void;local:(value:any)=>string})=>{
 const change=(service:any,field:any,value:any)=>{
  const next={...answers,[`${service.id}:${field.key}`]:value};
  for(const candidate of service.fields||[])if(candidate.show_if&&next[`${service.id}:${candidate.show_if.field_key}`]!==candidate.show_if.equals)delete next[`${service.id}:${candidate.key}`];
  onAnswersChange(next);
 };
 return <>{selectedServices.flatMap(service=>(service.fields||[]).map((field:any)=>{
  const answerKey=`${service.id}:${field.key}`,condition=field.show_if;
  if(condition&&answers[`${service.id}:${condition.field_key}`]!==condition.equals)return null;
  const value=answers[answerKey]??'',label=local(field.label)||field.key;
  return <Field key={answerKey} label={label}>{field.type==='select'?<select data-testid={`dynamic-field-${field.key}`} required={field.required} value={value} onChange={e=>change(service,field,e.target.value)}><option value="">—</option>{(field.options||[]).map((option:string)=><option key={option} value={option}>{option}</option>)}</select>:field.type==='textarea'?<textarea data-testid={`dynamic-field-${field.key}`} required={field.required} maxLength={field.max_length||5000} value={value} onChange={e=>change(service,field,e.target.value)}/>:field.type==='checkbox'?<input data-testid={`dynamic-field-${field.key}`} type="checkbox" required={field.required} checked={value===true} onChange={e=>change(service,field,e.target.checked)}/>:<input data-testid={`dynamic-field-${field.key}`} type={field.type==='number'?'number':field.type==='email'?'email':field.type==='date'?'date':'text'} min={field.type==='number'?field.min:undefined} max={field.type==='number'?field.max:undefined} step={field.type==='number'?'any':undefined} maxLength={['text','email'].includes(field.type)?field.max_length:undefined} required={field.required} value={value} onChange={e=>change(service,field,field.type==='number'?(e.target.value===''?'':Number(e.target.value)):e.target.value)}/>}</Field>;
 }))}</>;
};
export const FileOrderDetail=()=>{const{id}=useParams();const{t,error,local}=useApp();const portal=useLocation().pathname.startsWith('/portal');const[d,setD]=useState<any>(null),[busy,setBusy]=useState(false);const load=()=>api(`/file-orders/${id}`).then(setD).catch(error);useResourceEffect(()=>{load();},[id]);if(!d)return <div className="page-loading"><span className="loader"/></div>;return <><Link data-testid="file-back" className="back-link" to={`${portal?'/portal':'/workspace'}/files`}><ArrowLeft size={16}/>{t('files')}</Link><PageHeading title={d.order_no} subtitle={`${d.customer_name} · ${d.vehicle}`} action={<Badge value={d.status}/>}/><div className="file-detail-grid"><section className="detail-section"><h2>{t('services')}</h2>{d.items.map((i:any)=><div className="detail-line" key={i.id} data-testid={`file-order-item-${i.id}`}><strong>{local(i.name)}</strong><span>{i.token_price} {t('tokens')}</span></div>)}<div className="detail-line total"><strong>{t('total')}</strong><strong>{d.token_total} {t('tokens')}</strong></div><p data-testid="file-order-notes-text">{d.notes}</p><Notice>{t('financial_gate')}</Notice></section><section className="detail-section"><h2>{t('documents')}</h2><label className="upload-drop" data-testid="file-upload-zone"><Upload size={28}/><span>{busy?t('loading'):t('documents')}</span><small>BIN · ORI · MOD · PDF · PNG · JPG · 20 MB</small><input data-testid="file-upload-input" type="file" disabled={busy} accept=".bin,.ori,.mod,.pdf,.png,.jpg,.jpeg,.txt,.csv,.log" onChange={async e=>{const file=e.target.files?.[0];if(!file)return;setBusy(true);try{await uploadFile(`/file-orders/${id}/upload`,file);toast.success(t('saved'));load();}catch(e){error(e);}finally{setBusy(false);e.target.value='';}}}/></label>{d.assets.map((f:any)=>{const approvedOutput=d.items.some((i:any)=>i.state==='fulfilled'&&i.delivery_asset_id===f.id);const canDownload=f.status==='clean'&&(!portal||f.role==='input'||approvedOutput);return <div className="file-asset-row" key={f.id} data-testid={`file-asset-${f.id}`}><FileText size={20}/><div><strong>{f.original_filename}</strong><small>{(f.size/1024).toFixed(1)} KB · v{f.version_no}</small></div><Badge value={f.status}/>{canDownload&&<button data-testid={`download-file-${f.id}`} aria-label={t('download_file')} onClick={()=>download(`/files/${f.id}/download`,f.original_filename).catch(error)}><Download size={15}/></button>}</div>;})}</section></div></>;};
