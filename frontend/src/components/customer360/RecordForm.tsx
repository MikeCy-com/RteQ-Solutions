import React,{useState} from 'react';
import {Plus,Trash2,Eye,EyeOff} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {Modal,Field,Button,FormActions} from '../Elements';
import {InlineError} from '../InlineError';
import {cLabel} from '../../customer360-labels';

const maskIdentifier=(value:string)=>{const text=String(value||'');if(!text)return '';const visible=Math.min(4,Math.max(1,text.length-1));return '•'.repeat(text.length-visible)+text.slice(-visible);};

export type Spec={key:string;type?:string;required?:boolean;options?:string[];value?:any};
const text=(key:string,required=false,type='text',value:any=''):Spec=>({key,required,type,value});
const select=(key:string,options:string[],value?:string):Spec=>({key,type:'select',options,value:value||options[0]});
const check=(key:string,value=false):Spec=>({key,type:'checkbox',value});
export const recordSpecs=(kind:string):Spec[]=>{
 if(kind==='tools')return [text('product_id',false,'product'),text('name',true),text('brand',true),text('serial_number',true),text('sku'),text('internal_tool_id'),text('purchase_date',false,'date'),text('purchase_reference'),text('selling_company'),text('warranty_start',false,'date'),text('warranty_end',false,'date'),select('status',['active','inactive','repair','retired','transferred']),text('technician_group'),text('internal_notes',false,'textarea')];
 if(['updates','support-licenses','subscriptions'].includes(kind))return [text('name',true),text('tool_id',kind==='updates','tool',null),text('license_type',true,'text','standard'),text('activation_reference'),text('starts_at',true,'date'),text('ends_at',true,'date'),text('renewal_date',false,'date'),select('status',['active','expired','suspended','cancelled']),text('renewal_price_minor',false,'number',0),text('currency',true,'text','EUR'),text('purchase_reference'),...(kind==='support-licenses'?[{key:'categories',type:'checks',options:['technical','remote','diagnostics','programming','file_services'],value:['technical']},check('remote_eligible'),text('conditions',false,'textarea')]:[]),...(kind==='subscriptions'?[text('provider'),select('billing_frequency',['monthly','quarterly','annual','other']),text('cancellation_details',false,'textarea')]:[]),{key:'alert_days',type:'checks-number',options:['30','14','7'],value:[30,14,7]},text('internal_notes',false,'textarea')];
 if(kind==='contacts')return [text('name',true),text('first_name'),text('last_name'),text('email',true,'email'),text('phone'),text('mobile'),text('position'),select('language',['en','el']),check('primary'),check('billing'),check('technical'),check('transactional_email',true),text('portal_user_id',false,'member',null),check('portal_enabled'),{key:'portal_permissions',type:'checks',options:['customer.read','tools.read','tools.write','licenses.read','support.read','support.write','file.read','file.write','finance.read','finance.write','message.read','message.write','remote.read','remote.write','customer.documents.read'],value:['customer.read','tools.read','licenses.read','support.read','support.write','message.read','message.write']}];
 if(kind==='vehicles')return [text('make',true),text('model',true),text('year',false,'number',null),text('engine'),text('transmission'),text('fuel_type'),text('ecu_identifier'),text('tcu_identifier'),text('vin'),text('license_plate'),text('registration_country'),text('mileage_km',false,'number',null),text('modifications',false,'textarea'),text('technical_details',false,'textarea'),text('internal_notes',false,'textarea')];
 return [text('text',true,'textarea'),text('category'),select('priority',['normal','high','urgent']),check('pinned')];
};
export const Fields=({specs,f,setF,options={},prefix='c360',readonly=[]}:{specs:Spec[];f:any;setF:(v:any)=>void;options?:any;prefix?:string;readonly?:string[]})=>{
 const{language,local}=useApp();const L=(k:string)=>cLabel(k,language);
 const change=(s:Spec,value:any)=>{
  let next={...f,[s.key]:value};
  if(s.type==='product'&&value&&'serial_number' in f){const p=options.products?.find((x:any)=>x.id===value);if(p)next={...next,name:local(p.title),brand:p.brand,sku:p.sku};}
  setF(next);
 };
 return <div className="form-grid">{specs.map(s=><Field key={s.key} label={L(s.key)+(s.required?' *':'')}>
  {s.type==='textarea'?<textarea data-testid={`${prefix}-${s.key}`} value={f[s.key]??''} required={s.required} maxLength={s.key==='text'?10000:5000} onChange={e=>change(s,e.target.value)}/>:
  s.type==='checkbox'?<input data-testid={`${prefix}-${s.key}`} type="checkbox" checked={!!f[s.key]} onChange={e=>change(s,e.target.checked)}/>:
  s.type?.startsWith('checks')?<div className="c360-checkboxes">{s.options?.map(v=>{const val=s.type==='checks-number'?Number(v):v;return <label key={v}><input data-testid={`${prefix}-${s.key}-${v}`} type="checkbox" checked={(f[s.key]||[]).includes(val)} onChange={e=>change(s,e.target.checked?[...(f[s.key]||[]),val]:(f[s.key]||[]).filter((a:any)=>a!==val))}/>{L(v)}</label>;})}</div>:
  ['select','product','tool','staff','organization','invoice','payment','ticket','endpoint','vehicle','member'].includes(s.type||'')?<select data-testid={`${prefix}-${s.key}`} required={s.required} disabled={readonly.includes(s.key)} value={f[s.key]??''} onChange={e=>change(s,e.target.value||null)}>
   {s.type==='select'?s.options?.map(v=><option key={v} value={v}>{L(v)}</option>):<><option value="">{s.type==='product'?L('manual_product'):s.type==='tool'?L('customer_wide'):'—'}</option>{(options[({product:'products',tool:'tools',staff:'staff',organization:'organizations',invoice:'invoices',payment:'payments',ticket:'tickets',endpoint:'endpoints',vehicle:'vehicles',member:'members'} as any)[s.type!]]||[]).map((r:any)=><option value={r.id} key={r.id}>{r.title?local(r.title):r.name||r.invoice_no||r.reference||r.subject||(r.make?`${r.make} ${r.model}`:r.id)}{r.serial_number?' · '+r.serial_number:''}</option>)}</>}
  </select>:<input data-testid={`${prefix}-${s.key}`} required={s.required} readOnly={readonly.includes(s.key)} type={s.type||'text'} min={s.type==='number'?0:undefined} maxLength={500} value={s.type==='date'?(f[s.key]||'').slice(0,10):f[s.key]??''} onChange={e=>change(s,s.type==='number'?(e.target.value===''?null:Number(e.target.value)):e.target.value)}/>}</Field>)}</div>;
};

export const RecordForm=({cid,kind,initial,options,onClose,onSaved}:{cid:string;kind:string;initial:any;options:any;onClose:()=>void;onSaved:()=>void})=>{
 const{language,user}=useApp();const L=(k:string)=>cLabel(k,language);const specs=recordSpecs(kind);
 const[f,setF]=useState<any>(()=>Object.fromEntries(specs.map(s=>[s.key,initial?.[s.key]??(s.key==='tool_id'&&options.selectedTool?options.selectedTool:s.value)])));
 const[points,setPoints]=useState<any[]>((initial?.remote_endpoints||[]).map((e:any)=>Object.fromEntries(['id','name','platform','teamviewer_id','device_identifier','preparation','enabled'].map(k=>[k,e[k]??(k==='enabled'?true:'')]))));
 const[busy,setBusy]=useState(false),[error,setError]=useState<any>(null);
 const[sensitiveOpen,setSensitiveOpen]=useState(false),[sensitiveBusy,setSensitiveBusy]=useState(false);
 const license=['updates','support-licenses','subscriptions'].includes(kind);
 const staffUser=user.roles?.some((role:string)=>!['customer','dealer'].includes(role));
 const customerSelf=!staffUser&&user.roles?.includes('customer')&&!user.roles?.includes('dealer');
 const canRevealSensitiveIdentifiers=kind==='vehicles'&&!!initial&&(customerSelf||user.permissions?.includes('vehicles.sensitive.read'))&&(initial.vin_available||initial.license_plate_available);
 const toggleSensitiveIdentifiers=async()=>{if(!initial||sensitiveBusy)return;if(sensitiveOpen){setSensitiveOpen(false);return;}setSensitiveBusy(true);setError(null);try{const values=await api(`/customers/${cid}/360/records/vehicles/${initial.id}/identifiers`);setF((current:any)=>({...current,...values}));setSensitiveOpen(true);}catch(e){setError(e);}finally{setSensitiveBusy(false);}};
 const displayF=kind==='vehicles'&&initial&&!sensitiveOpen?{...f,vin:maskIdentifier(f.vin),license_plate:maskIdentifier(f.license_plate)}:f;
 const editFields=(next:any)=>{if(kind==='vehicles'&&initial&&!sensitiveOpen){setF((current:any)=>({...next,vin:current.vin,license_plate:current.license_plate}));return;}setF(next);};
 return <Modal open onClose={onClose} title={`${L(initial?'edit':'add')} · ${L(kind)}`}><form onSubmit={async e=>{e.preventDefault();setBusy(true);setError(null);try{let data={...f,...(kind==='tools'?{remote_endpoints:points}:{}),...(initial?{record_version:initial.record_version}:{})};if(!data.product_id&&kind==='tools')data.product_id=null;await api(`/customers/${cid}/360/records/${kind}${initial?'/'+initial.id:''}`,initial?'PUT':'POST',data);toast.success(L('save'));onSaved();onClose();}catch(e){setError(e);}finally{setBusy(false);}}}>
 <InlineError id="c360-record-error" error={error}/><Fields specs={specs} f={displayF} setF={editFields} options={options} readonly={[...(license&&initial?['status',...(initial.starts_at?['starts_at']:[]),...(initial.ends_at?['ends_at']:[])]:[]),...(kind==='vehicles'&&initial&&!sensitiveOpen?['vin','license_plate']:[])]}/>
 {canRevealSensitiveIdentifiers&&<Button type="button" variant="secondary small" data-testid="c360-vehicle-identifiers-toggle" disabled={sensitiveBusy} onClick={toggleSensitiveIdentifiers}>{sensitiveOpen?<EyeOff size={15}/>:<Eye size={15}/>} {language==='el'?(sensitiveOpen?'Απόκρυψη VIN και πινακίδας':'Προβολή VIN και πινακίδας'):(sensitiveOpen?'Hide VIN and plate':'Reveal VIN and plate')}</Button>}
 {kind==='tools'&&user.permissions.includes('remote.manage')&&<fieldset className="c360-endpoints"><legend>{L('remote_endpoints')}</legend>{points.map((p,i)=><div className="c360-endpoint-editor" key={p.id||i}><Fields prefix={`c360-endpoint-${i}`} specs={[text('name',true),select('platform',['windows','android']),text('teamviewer_id',true),text('device_identifier'),text('preparation',false,'textarea'),check('enabled',true)]} f={p} setF={v=>setPoints(points.map((x,n)=>n===i?v:x))}/><Button type="button" variant="secondary small" data-testid={`c360-remove-endpoint-${i}`} onClick={()=>setPoints(points.filter((_,n)=>n!==i))}><Trash2 size={14}/>{L('remove')}</Button></div>)}<Button type="button" variant="secondary small" data-testid="c360-add-endpoint" onClick={()=>setPoints([...points,{id:null,name:'',platform:'windows',teamviewer_id:'',device_identifier:'',preparation:'',enabled:true}])}><Plus size={15}/>{L('new_endpoint')}</Button></fieldset>}
 <FormActions busy={busy} onClose={onClose}/></form></Modal>;
};
