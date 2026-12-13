import EuroInput from '../EuroInput';
import {useEditConfirmation} from '../EditConfirmation';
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
const localDateTime=(value:any)=>{if(!value)return '';const date=new Date(value);if(Number.isNaN(date.getTime()))return '';return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);};
const identifierLines=(value:any):string[]=>String(value||'').split(/\r?\n|[,;]/).map(value=>value.trim()).filter(Boolean);
const vehicleUnitForm=(unit:any={})=>({unit_type:unit.unit_type||'ecu',manufacturer:unit.manufacturer||'',model:unit.model||'',hardware_ids:Array.isArray(unit.hardware_ids)?unit.hardware_ids.join('\n'):'',software_ids:Array.isArray(unit.software_ids)?unit.software_ids.join('\n'):'',calibration_ids:Array.isArray(unit.calibration_ids)?unit.calibration_ids.join('\n'):''});
const vehicleUnitPayload=(unit:any)=>({unit_type:unit.unit_type,manufacturer:unit.manufacturer.trim(),model:unit.model.trim(),hardware_ids:identifierLines(unit.hardware_ids),software_ids:identifierLines(unit.software_ids),calibration_ids:identifierLines(unit.calibration_ids)});
const vehicleUnitHasData=(unit:any)=>[unit.manufacturer,unit.model,unit.hardware_ids,unit.software_ids,unit.calibration_ids].some(value=>String(value||'').trim());
const vehicleUnitLabel=(language:string,en:string,el:string)=>language==='el'?el:en;

export const recordSpecs=(kind:string):Spec[]=>{
 if(kind==='tools')return [text('product_id',false,'product'),text('name',true),text('brand',true),text('serial_number',true),text('sku'),text('internal_tool_id'),text('purchase_date',false,'date'),text('purchase_reference'),text('selling_company'),text('warranty_start',false,'date'),text('warranty_end',false,'date'),select('status',['active','inactive','repair','retired','transferred']),text('technician_group'),text('internal_notes',false,'textarea')];
 if(['updates','support-licenses','subscriptions'].includes(kind))return [text('name',true),text('tool_id',kind==='updates','tool',null),text('license_type',true,'text','standard'),text('activation_reference'),text('starts_at',true,'date'),text('ends_at',true,'date'),text('renewal_date',false,'date'),select('status',['active','expired','suspended','cancelled']),text('renewal_price_minor',false,'number',0),text('currency',true,'text','EUR'),text('purchase_reference'),...(kind==='support-licenses'?[{key:'categories',type:'checks',options:['technical','remote','diagnostics','programming','file_services'],value:['technical']},check('remote_eligible'),text('conditions',false,'textarea')]:[]),...(kind==='subscriptions'?[text('provider'),select('billing_frequency',['monthly','quarterly','annual','other']),text('cancellation_details',false,'textarea')]:[]),{key:'alert_days',type:'checks-number',options:['30','14','7'],value:[30,14,7]},text('internal_notes',false,'textarea')];
 if(kind==='contacts')return [text('name',true),text('first_name'),text('last_name'),text('email',true,'email'),text('phone'),text('mobile'),text('position'),select('language',['en','el']),check('primary'),check('billing'),check('technical'),check('transactional_email',true),text('portal_user_id',false,'member',null),check('portal_enabled'),{key:'portal_permissions',type:'checks',options:['customer.read','tools.read','tools.write','licenses.read','support.read','support.write','file.read','file.write','finance.read','finance.write','message.read','message.write','remote.read','remote.write','customer.documents.read','customer.activity.read'],value:['customer.read']}];
 if(kind==='vehicles')return [text('make',true),text('model',true),text('year',false,'number',null),text('engine'),text('transmission'),text('fuel_type'),text('ecu_identifier'),text('tcu_identifier'),text('vin'),text('license_plate'),text('registration_country'),text('mileage_km',false,'number',null),text('modifications',false,'textarea'),text('technical_details',false,'textarea'),text('internal_notes',false,'textarea')];
 return [text('text',true,'textarea'),text('category'),select('priority',['normal','high','urgent']),check('pinned'),{key:'attachment_id',type:'document'},text('reminder_at',false,'datetime-local',null),{key:'mention_user_id',type:'note-staff'}];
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
  ['select','product','tool','staff','organization','invoice','payment','ticket','endpoint','vehicle','member','document','note-staff'].includes(s.type||'')?<select data-testid={`${prefix}-${s.key}`} required={s.required} disabled={readonly.includes(s.key)} value={f[s.key]??''} onChange={e=>change(s,e.target.value||null)}>
   {s.type==='select'?s.options?.map(v=><option key={v} value={v}>{L(v)}</option>):<><option value="">{s.type==='product'?L('manual_product'):s.type==='tool'?(s.required?(language==='el'?'Επιλέξτε αγορασμένο εργαλείο':'Select purchased tool'):L('customer_wide')):s.type==='document'?L('no_attachment'):'—'}</option>{s.type==='document'&&f[s.key]&&!options.documents?.some((r:any)=>r.id===f[s.key]&&r.status==='clean')&&<option value={f[s.key]}>{L('existing_attachment')}</option>}{s.type==='note-staff'&&f[s.key]&&!options.note_staff?.some((r:any)=>r.id===f[s.key])&&<option value={f[s.key]}>{L('unavailable_staff')}</option>}{(options[({product:'products',tool:'tools',staff:'staff',organization:'organizations',invoice:'invoices',payment:'payments',ticket:'tickets',endpoint:'endpoints',vehicle:'vehicles',member:'members',document:'documents','note-staff':'note_staff'} as any)[s.type!]]||[]).filter((r:any)=>s.type!=='document'||r.status==='clean').map((r:any)=><option value={r.id} key={r.id}>{r.title?local(r.title):r.original_filename||r.name||r.invoice_no||r.reference||r.subject||(r.make?`${r.make} ${r.model}`:r.id)}{r.serial_number?' · '+r.serial_number:''}</option>)}</>}
  </select>:s.key.endsWith('_minor')?<EuroInput data-testid={`${prefix}-${s.key}`} required={s.required} readOnly={readonly.includes(s.key)} currency={f.currency} value={f[s.key]??''} onMinor={v=>change(s,v===''?null:Number(v))}/>:<input data-testid={`${prefix}-${s.key}`} required={s.required} readOnly={readonly.includes(s.key)} type={s.type||'text'} min={s.type==='number'?0:undefined} maxLength={500} value={s.type==='date'?(f[s.key]||'').slice(0,10):s.type==='datetime-local'?localDateTime(f[s.key]):f[s.key]??''} onChange={e=>change(s,s.type==='number'?(e.target.value===''?null:Number(e.target.value)):e.target.value)}/>}</Field>)}</div>;
};

export const RecordForm=({cid,kind,initial,options,onClose,onSaved}:{cid:string;kind:string;initial:any;options:any;onClose:()=>void;onSaved:()=>void})=>{
 const confirmation=useEditConfirmation();
 const{language,user}=useApp();const L=(k:string)=>cLabel(k,language);const specs=recordSpecs(kind);
 const[f,setF]=useState<any>(()=>Object.fromEntries(specs.map(s=>[s.key,initial?.[s.key]??(kind==='tools'?options.registration?.[s.key]:undefined)??(s.key==='tool_id'&&options.selectedTool?options.selectedTool:s.value)])));
 const[points,setPoints]=useState<any[]>((initial?.remote_endpoints||[]).map((e:any)=>Object.fromEntries(['id','name','platform','teamviewer_id','device_identifier','preparation','enabled'].map(k=>[k,e[k]??(k==='enabled'?true:'')]))));
 const[technicalUnits,setTechnicalUnits]=useState<any[]>(()=>((initial?.technical_control_units||[]) as any[]).map(vehicleUnitForm));
 const[busy,setBusy]=useState(false),[error,setError]=useState<any>(null);
 const[sensitiveOpen,setSensitiveOpen]=useState(false),[sensitiveBusy,setSensitiveBusy]=useState(false);
 const license=['updates','support-licenses','subscriptions'].includes(kind);
 const staffUser=user.roles?.some((role:string)=>!['customer','dealer'].includes(role));
 const customerSelf=!staffUser&&user.roles?.includes('customer')&&!user.roles?.includes('dealer');
 const canRevealSensitiveIdentifiers=kind==='vehicles'&&!!initial&&(customerSelf||user.permissions?.includes('vehicles.sensitive.read'))&&(initial.vin_available||initial.license_plate_available);
 const toggleSensitiveIdentifiers=async()=>{if(!initial||sensitiveBusy)return;if(sensitiveOpen){setSensitiveOpen(false);return;}setSensitiveBusy(true);setError(null);try{const values=await api(`/customers/${cid}/360/records/vehicles/${initial.id}/identifiers`);setF((current:any)=>({...current,...values}));setSensitiveOpen(true);}catch(e){setError(e);}finally{setSensitiveBusy(false);}};
 const displayF=kind==='vehicles'&&initial&&!sensitiveOpen?{...f,vin:maskIdentifier(f.vin),license_plate:maskIdentifier(f.license_plate)}:f;
 const editFields=(next:any)=>{if(kind==='vehicles'&&initial&&!sensitiveOpen){setF((current:any)=>({...next,vin:current.vin,license_plate:current.license_plate}));return;}setF(next);};
 return <Modal open onClose={onClose} title={`${L(initial?'edit':'add')} · ${L(kind)}`}><form onSubmit={async e=>{e.preventDefault();
  if(busy||!await confirmation.ask('save',L(initial?'edit':'add')+' · '+L(kind),initial?.record_version))return;
  setBusy(true);setError(null);try{let data={...f,...(kind==='tools'?{remote_endpoints:points}:{}),...(kind==='vehicles'?{technical_control_units:technicalUnits.filter(vehicleUnitHasData).map(vehicleUnitPayload)}:{}),...(initial?{record_version:initial.record_version}:{})};if(!data.product_id&&kind==='tools')data.product_id=null;if(kind==='notes')data.reminder_at=data.reminder_at?new Date(data.reminder_at).toISOString():null;await api(`/customers/${cid}/360/records/${kind}${initial?'/'+initial.id:''}`,initial?'PUT':'POST',data);toast.success(L('save'));onSaved();onClose();}catch(e){setError(e);}finally{setBusy(false);}}}>
 <InlineError id="c360-record-error" error={error}/>{license&&<p className="c360-licence-form-help" data-testid="c360-licence-form-guidance">{language==='el'?
 (initial?'Αυτή η οθόνη αλλάζει μόνο τα στοιχεία. Για ημερομηνίες λήξης ή κατάσταση χρησιμοποιήστε τις ενέργειες Ανανέωση / Αναστολή / Επανενεργοποίηση στην άδεια.':'Καταχωρίστε άδεια που ανήκει στον πελάτη. Δεν πραγματοποιείται αυτόματα αγορά, πληρωμή ή ανανέωση μέσω αυτής της φόρμας.'):
 (initial?'Edit details here. Use the licence record’s Renew / Suspend / Reactivate actions to change coverage dates or status.':'Register a customer entitlement here. This form does not make a purchase, charge the wallet, or renew an existing licence.')}</p>}
 {kind==='contacts'&&staffUser&&user.permissions?.includes('customer.settings.write')&&<fieldset className="c360-endpoints">
  <legend>{language==='el'?'Αιτήματα υποστήριξης':'Support requests'}</legend>
  <p>{language==='el'?'Απαιτούνται ενεργή πύλη, ανάγνωση και υποβολή αιτημάτων και ενεργή άδεια στο εργαλείο.':'The portal must be enabled for this customer. Technical requests also require a support licence on the selected tool.'}</p>
  <Button type="button" variant="secondary small" disabled={busy||(!f.portal_user_id||f.portal_enabled)&&['support.read','support.write'].every(key=>f.portal_permissions?.includes(key))}
   data-testid="contact-allow-support" onClick={()=>setF({...f,portal_enabled:f.portal_user_id?true:f.portal_enabled,
    portal_permissions:Array.from(new Set([...(f.portal_permissions||[]),'customer.read','support.read','support.write']))})}>
   {language==='el'?'Προσθήκη πρόσβασης υποστήριξης':'Allow reading and submitting support requests'}
  </Button>
  <p>{language==='el'?'Πρόσβαση γκαράζ για συνδεδεμένα μέλη':'Garage access for linked members'}</p>
  {(['read','write'] as const).map(mode=><Button type="button" key={mode} variant="secondary small" disabled={busy}
   onClick={()=>setF({...f,portal_permissions:[...(f.portal_permissions||[]).filter((p:string)=>!['tools.read','tools.write'].includes(p)),'tools.read',...(mode==='write'?['tools.write']:[])]})}>
    {mode==='read'?(language==='el'?'Προβολή οχημάτων και εργαλείων':'View vehicles and tools'):(language==='el'?'Διαχείριση οχημάτων και εργασιών':'Manage vehicles and jobs')}</Button>)}
 </fieldset>}
 {kind==='support-licenses'&&<p className="c360-licence-form-help">{language==='el'?'Για τεχνική υποστήριξη, συνδέστε το συγκεκριμένο εργαλείο και επιλέξτε Τεχνική.':'For portal support, select the purchased tool and the Technical category. An unlinked licence will not unlock device requests.'}</p>}
 <Fields specs={kind==='vehicles'&&!staffUser?specs.filter(s=>s.key!=='internal_notes'):specs} f={displayF} setF={editFields} options={options} readonly={[...(license&&initial?['status',...(initial.starts_at?['starts_at']:[]),...(initial.ends_at?['ends_at']:[])]:[]),...(kind==='vehicles'&&initial&&!sensitiveOpen?['vin','license_plate']:[])]}/>{kind==='vehicles'&&<fieldset className="c360-endpoints c360-vehicle-control-units" data-testid="c360-vehicle-control-units">
   <legend>{vehicleUnitLabel(language,'Reported control units','Μονάδες ελέγχου')}</legend>
   <p>{vehicleUnitLabel(language,'Add the ECU, TCU or other control units installed in this vehicle. Enter one identifier per line.','Προσθέστε τις ECU, TCU ή άλλες μονάδες ελέγχου του οχήματος. Καταχωρίστε ένα αναγνωριστικό ανά γραμμή.')}</p>
   {technicalUnits.map((unit,i)=><div className="c360-endpoint-editor" key={i} data-testid={'c360-vehicle-control-unit-'+i}>
    <Field label={vehicleUnitLabel(language,'Unit type','Τύπος μονάδας')}><select data-testid={'c360-vehicle-control-unit-'+i+'-type'} value={unit.unit_type} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,unit_type:e.target.value}:row))}><option value="ecu">ECU</option><option value="tcu">TCU</option><option value="other">{vehicleUnitLabel(language,'Other','Άλλη')}</option></select></Field>
    <Field label={vehicleUnitLabel(language,'Manufacturer','Κατασκευαστής')}><input data-testid={'c360-vehicle-control-unit-'+i+'-manufacturer'} maxLength={120} value={unit.manufacturer} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,manufacturer:e.target.value}:row))}/></Field>
    <Field label={vehicleUnitLabel(language,'Model','Μοντέλο')}><input data-testid={'c360-vehicle-control-unit-'+i+'-model'} maxLength={120} value={unit.model} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,model:e.target.value}:row))}/></Field>
    <Field label={vehicleUnitLabel(language,'Hardware identifiers','Αναγνωριστικά υλικού')}><textarea data-testid={'c360-vehicle-control-unit-'+i+'-hardware'} maxLength={4000} value={unit.hardware_ids} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,hardware_ids:e.target.value}:row))}/></Field>
    <Field label={vehicleUnitLabel(language,'Software identifiers','Αναγνωριστικά λογισμικού')}><textarea data-testid={'c360-vehicle-control-unit-'+i+'-software'} maxLength={4000} value={unit.software_ids} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,software_ids:e.target.value}:row))}/></Field>
    <Field label={vehicleUnitLabel(language,'Calibration identifiers','Αναγνωριστικά βαθμονόμησης')}><textarea data-testid={'c360-vehicle-control-unit-'+i+'-calibration'} maxLength={4000} value={unit.calibration_ids} onChange={e=>setTechnicalUnits(technicalUnits.map((row,n)=>n===i?{...row,calibration_ids:e.target.value}:row))}/></Field>
    <Button type="button" variant="secondary small" data-testid={'c360-remove-vehicle-control-unit-'+i} onClick={()=>setTechnicalUnits(technicalUnits.filter((_,n)=>n!==i))}><Trash2 size={14}/>{L('remove')}</Button>
   </div>)}
   <Button type="button" variant="secondary small" data-testid="c360-add-vehicle-control-unit" onClick={()=>setTechnicalUnits([...technicalUnits,vehicleUnitForm()])}><Plus size={15}/>{vehicleUnitLabel(language,'Add control unit','Προσθήκη μονάδας ελέγχου')}</Button>
  </fieldset>}
 {canRevealSensitiveIdentifiers&&<Button type="button" variant="secondary small" data-testid="c360-vehicle-identifiers-toggle" disabled={sensitiveBusy} onClick={toggleSensitiveIdentifiers}>{sensitiveOpen?<EyeOff size={15}/>:<Eye size={15}/>} {language==='el'?(sensitiveOpen?'Απόκρυψη VIN και πινακίδας':'Προβολή VIN και πινακίδας'):(sensitiveOpen?'Hide VIN and plate':'Reveal VIN and plate')}</Button>}
 {kind==='tools'&&user.permissions.includes('remote.manage')&&<fieldset className="c360-endpoints"><legend>{L('remote_endpoints')}</legend>{points.map((p,i)=><div className="c360-endpoint-editor" key={p.id||i}><Fields prefix={`c360-endpoint-${i}`} specs={[text('name',true),select('platform',['windows','android']),text('teamviewer_id',true),text('device_identifier'),text('preparation',false,'textarea'),check('enabled',true)]} f={p} setF={v=>setPoints(points.map((x,n)=>n===i?v:x))}/><Button type="button" variant="secondary small" data-testid={`c360-remove-endpoint-${i}`} onClick={()=>setPoints(points.filter((_,n)=>n!==i))}><Trash2 size={14}/>{L('remove')}</Button></div>)}<Button type="button" variant="secondary small" data-testid="c360-add-endpoint" onClick={()=>setPoints([...points,{id:null,name:'',platform:'windows',teamviewer_id:'',device_identifier:'',preparation:'',enabled:true}])}><Plus size={15}/>{L('new_endpoint')}</Button></fieldset>}
 <FormActions busy={busy} onClose={onClose}/></form>{confirmation.dialog}</Modal>;
};
