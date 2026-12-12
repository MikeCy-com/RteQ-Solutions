import VehicleReference,{EngineDirectory} from '../components/VehicleReference';
import VehiclePicker,{types,categoryName,browsePath} from '../components/VehiclePicker';
import {useEditConfirmation} from '../components/EditConfirmation';
import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {useApp} from '../context';
import {api} from '../api';
import {toast} from 'sonner';
import {Badge,Button,Empty,Field,FormActions,Modal,Notice,Tabs} from '../components/Elements';

type Group='makes'|'models'|'variants'|'control_units'|'compatibility_rules';
const endpoints:Record<Group,string>={makes:'vehicle-makes',models:'vehicle-models',variants:'vehicle-variants',control_units:'control-units',compatibility_rules:'compatibility-rules'};
const groupLabels:Record<Group,string>={makes:'Makes',models:'Models',variants:'Variants',control_units:'Control units',compatibility_rules:'Service fitment'};
const payloadFields:Record<Group,string[]>={
 makes:['record_version','name','slug','aliases','vehicle_types','status'],
 models:['record_version','make_id','vehicle_types','name','slug','aliases','status'],
 variants:['record_version','model_id','generation','name','model_year_start','model_year_end','production_year_start','production_year_end','market','body_style','drivetrain','fuel_type','displacement_cc','engine_code','cylinders','power_kw','transmission','verification_state','source_reference','confidence','verified_on','provider_ids','status'],
 control_units:['record_version','variant_id','unit_type','manufacturer','model','hardware_ids','software_ids','calibration_ids','read_methods','write_methods','verification_state','source_reference','verified_on','status'],
 compatibility_rules:['record_version','service_id','variant_id','control_unit_id','state','confidence','source_reference','verified_on','internal_notes']
};

const blank=(group:Group):any=>({
 makes:{name:'',slug:'',aliases:'',vehicle_types:['car'],status:'active'},
 models:{make_id:'',vehicle_types:[],name:'',slug:'',aliases:'',status:'active'},
 variants:{model_id:'',generation:'',name:'',model_year_start:'',model_year_end:'',production_year_start:'',production_year_end:'',market:'',body_style:'',drivetrain:'',fuel_type:'',displacement_cc:'',engine_code:'',cylinders:'',power_kw:'',transmission:'',verification_state:'needs_review',source_reference:'',confidence:'',verified_on:'',provider_ids:'',status:'active'},
 control_units:{variant_id:'',unit_type:'ecu',manufacturer:'',model:'',hardware_ids:'',software_ids:'',calibration_ids:'',read_methods:'',write_methods:'',verification_state:'needs_review',source_reference:'',verified_on:'',status:'active'},
 compatibility_rules:{service_id:'',variant_id:'',control_unit_id:'',state:'needs_review',confidence:'',source_reference:'',verified_on:'',internal_notes:''}
}[group]);

export default function TuningVehicleDatabase(){
 const{user,error,language}=useApp();
 const el=language==='el',confirm=useEditConfirmation();
 const label=(g:Group)=>el?({makes:'Μάρκες',models:'Μοντέλα',variants:'Εκδόσεις',control_units:'Μονάδες',compatibility_rules:'Συμβατότητα'}[g]):groupLabels[g];
 const [query,setQuery]=useState(''),[page,setPage]=useState(1),[category,setCategory]=useState('');
 const [parent,setParent]=useState<any>(null),[total,setTotal]=useState(0),[refresh,setRefresh]=useState(0);
 const [loading,setLoading]=useState(true),[failed,setFailed]=useState(false),[qualityOpen,showQuality]=useState(false);
 const [makeChoice,setMakeChoice]=useState<any>(null),[mergeTarget,setMergeTarget]=useState<any>(null);
 const go=(next:Group,record:any=null)=>{
  setParent(record);setPage(1);setSection(next);setQuery('');setCategory('');setMergeSource(null);setLoading(true);setRefresh(t=>t+1);
 };
 const[section,setSection]=useState<Group>('makes');
 const[rows,setRows]=useState<Record<Group,any[]>>({makes:[],models:[],variants:[],control_units:[],compatibility_rules:[]});
 const[services,setServices]=useState<any[]>([]);
 const[quality,setQuality]=useState<any>(null);
 const[editing,setEditing]=useState<{group:Group;row:any}|null>(null);
 const[importOpen,setImportOpen]=useState(false);
 const[importText,setImportText]=useState('');
 const[importPreview,setImportPreview]=useState<any>(null);
 const[mergeSource,setMergeSource]=useState<{group:Group;row:any}|null>(null);
 const[mergeTargetId,setMergeTargetId]=useState('');
 const[mergeOpen,setMergeOpen]=useState(false);
 const[busy,setBusy]=useState(false);
 const canManage=user.permissions?.includes('tuning.catalog.manage');
 const load=()=>setRefresh(t=>t+1);
 useResourceEffect(()=>{
  let active=true;setLoading(true);setFailed(false);
  const timer=setTimeout(()=>api(browsePath(section,query,page,parent?.id,category)).then(data=>{
   if(!active)return;
   setRows({makes:[],models:[],variants:[],control_units:[],compatibility_rules:[],...data.related,[section]:data.items});
   setTotal(data.total);setLoading(false);
  }).catch(reason=>{if(active){setLoading(false);setFailed(true);error(reason);}}),query?220:0);
  return ()=>{active=false;clearTimeout(timer);};
 },[user.id,section,query,page,parent?.id,category,refresh]);
 useResourceEffect(()=>{
  if(!qualityOpen)return;
  let active=true;setQuality(null);
  api('/tuning-catalog/quality-report').then(data=>{if(active)setQuality(data);}).catch(reason=>{if(active)error(reason);});
  return ()=>{active=false;};
 },[qualityOpen,refresh,user.id]);
 useResourceEffect(()=>{
  if(section!=='compatibility_rules')return;
  let active=true;api('/file-services').then(list=>{if(active)setServices(list);}).catch(error);
  return ()=>{active=false;};
 },[section,user.id]);
 const selectedVariants=editing?.group==='compatibility_rules'&&editing.row.variant_id?rows.variants.filter(v=>v.id===editing.row.variant_id):[];
 const getLabel=(g:Group,row:any)=>{
  if(g==='makes')return row.name;
  if(g==='models')return `${rows.makes.find(x=>x.id===row.make_id)?.name||'Unknown make'} ${row.name}`;
  if(g==='variants'){
   const model=rows.models.find(x=>x.id===row.model_id),make=rows.makes.find(x=>x.id===model?.make_id);
   return `${make?.name||'Unknown make'} ${model?.name||'Unknown model'} · ${row.generation?row.generation+' · ':''}${row.name}${row.engine_code?' · '+row.engine_code:''}`;
  }
  if(g==='control_units')return `${row.unit_type?.toUpperCase()} · ${row.manufacturer} ${row.model||''}`.trim();
  return `${services.find(s=>s.id===row.service_id)?.name?.en||'Service'} · ${rows.variants.find(v=>v.id===row.variant_id)?.name||'Vehicle'}${row.control_unit_id?' · control unit specific':''}`;
 };
 const toForm=(g:Group,row:any)=>{
  const value={...blank(g),...row};
  for(const key of ['aliases','hardware_ids','software_ids','calibration_ids','read_methods','write_methods'])if(Array.isArray(value[key]))value[key]=value[key].join(', ');
  if(g==='variants')value.provider_ids=Object.entries(value.provider_ids||{}).map(([provider,id])=>provider+':'+id).join('\n');
  return value;
 };
 const serialize=(g:Group,source:any)=>{
  const value=Object.fromEntries(payloadFields[g].filter(key=>source[key]!==undefined).map(key=>[key,source[key]]));
  for(const key of ['aliases','hardware_ids','software_ids','calibration_ids','read_methods','write_methods'])if(key in value)value[key]=String(value[key]||'').split(',').map((x:string)=>x.trim()).filter(Boolean);
  if(g==='variants'){
   const providerIds:any={};
   String(source.provider_ids||'').split(/\r?\n/).map((line:string)=>line.trim()).filter(Boolean).forEach((line:string)=>{
    const separator=line.indexOf(':');
    if(separator<=0||separator===line.length-1)throw new Error('Use provider:id on each external ID line.');
    const provider=line.slice(0,separator).trim().toLowerCase(),externalId=line.slice(separator+1).trim();
    if(!provider||!externalId||provider in providerIds)throw new Error('Provider names must be unique and each ID must be present.');
    providerIds[provider]=externalId;
   });
   value.provider_ids=providerIds;
  }
  for(const key of ['model_year_start','model_year_end','production_year_start','production_year_end','displacement_cc','cylinders','power_kw','confidence'])if(key in value)value[key]=value[key]===''||value[key]===null?null:Number(value[key]);
  if(g==='compatibility_rules'&&!value.control_unit_id)value.control_unit_id=null;
  return value;
 };
 const fields:Record<Group,{key:string;label:string;type?:string;options?:{value:string;label:string}[]}[]>={
  makes:[{key:'name',label:'Make name'},{key:'slug',label:'Slug'},{key:'aliases',label:'Aliases (comma separated)'},{key:'vehicle_types',label:'Vehicle types',type:'multi-select',options:types.map(x=>({value:x,label:categoryName(x,el)}))},{key:'status',label:'Record status',type:'select',options:['active','inactive','archived'].map(x=>({value:x,label:x}))}],
  models:[{key:'make_id',label:'Make',type:'select',options:rows.makes.filter(x=>x.status!=='archived').map(x=>({value:x.id,label:x.name}))},{key:'vehicle_types',label:el?'Τύποι οχήματος':'Vehicle types',type:'multi-select',options:(makeChoice?.vehicle_types||types).map((x:string)=>({value:x,label:categoryName(x,el)}))},{key:'name',label:'Model name'} ,{key:'slug',label:'Slug'},{key:'aliases',label:'Aliases (comma separated)'},{key:'status',label:'Record status',type:'select',options:['active','inactive','archived'].map(x=>({value:x,label:x}))}],
  variants:[{key:'model_id',label:'Model',type:'select',options:rows.models.filter(x=>x.status!=='archived').map(x=>({value:x.id,label:`${rows.makes.find(m=>m.id===x.make_id)?.name||''} ${x.name}`}))},{key:'generation',label:'Generation'},{key:'name',label:'Variant / engine description'},{key:'model_year_start',label:'Model year from',type:'number'},{key:'model_year_end',label:'Model year to',type:'number'},{key:'production_year_start',label:'Production year from',type:'number'},{key:'production_year_end',label:'Production year to',type:'number'},{key:'market',label:'Market'},{key:'body_style',label:'Body style'},{key:'drivetrain',label:'Drivetrain'},{key:'fuel_type',label:'Fuel type'},{key:'displacement_cc',label:'Displacement (cc)',type:'number'},{key:'engine_code',label:'Engine code'},{key:'cylinders',label:'Cylinders',type:'number'},{key:'power_kw',label:'Power (kW)',type:'number'},{key:'transmission',label:'Transmission'},{key:'verification_state',label:'Catalogue data review',type:'select',options:['needs_review','confirmed'].map(x=>({value:x,label:x.replaceAll('_',' ')}))},{key:'source_reference',label:'Vehicle data source'},{key:'confidence',label:'Data confidence (0–100)',type:'number'},{key:'verified_on',label:'Last verified on',type:'date'},{key:'provider_ids',label:'External provider IDs (provider:id per line)',type:'textarea'},{key:'status',label:'Record status',type:'select',options:['active','inactive','archived'].map(x=>({value:x,label:x}))}],
  control_units:[{key:'variant_id',label:'Vehicle variant',type:'select',options:rows.variants.filter(x=>x.status!=='archived').map(x=>({value:x.id,label:getLabel('variants',x)}))},{key:'unit_type',label:'Unit type',type:'select',options:['ecu','tcu'].map(x=>({value:x,label:x.toUpperCase()}))},{key:'manufacturer',label:'Manufacturer'},{key:'model',label:'Unit model'},{key:'hardware_ids',label:'Hardware IDs (comma separated)'},{key:'software_ids',label:'Software IDs (comma separated)'},{key:'calibration_ids',label:'Calibration IDs (comma separated)'},{key:'read_methods',label:'Read methods (comma separated)'},{key:'write_methods',label:'Write methods (comma separated)'},{key:'verification_state',label:'Verification',type:'select',options:['needs_review','confirmed','unsupported'].map(x=>({value:x,label:x.replaceAll('_',' ')}))},{key:'source_reference',label:'Evidence source reference'},{key:'verified_on',label:'Verified on',type:'date'},{key:'status',label:'Record status',type:'select',options:['active','inactive','archived'].map(x=>({value:x,label:x}))}],
  compatibility_rules:[{key:'service_id',label:'File service',type:'select',options:services.filter(x=>x.status!=='archived').map(x=>({value:x.id,label:x.name?.en||x.id}))},{key:'variant_id',label:'Vehicle variant',type:'select',options:rows.variants.filter(x=>x.status!=='archived').map(x=>({value:x.id,label:getLabel('variants',x)}))},{key:'control_unit_id',label:'Control unit (optional)',type:'select',options:selectedVariants.flatMap(v=>rows.control_units.filter(u=>u.variant_id===v.id&&u.status!=='archived').map(u=>({value:u.id,label:`${v.name} · ${u.unit_type.toUpperCase()} ${u.manufacturer} ${u.model}`})))},{key:'state',label:'Compatibility state',type:'select',options:['needs_review','confirmed','unsupported','restricted'].map(x=>({value:x,label:x.replaceAll('_',' ')}))},{key:'confidence',label:'Confidence (0–100)',type:'number'},{key:'source_reference',label:'Evidence source reference'},{key:'verified_on',label:'Verified on',type:'date'},{key:'internal_notes',label:'Internal review notes',type:'textarea'}]
 };
 const add=(group:Group,record:any=null)=>{
  const field=({models:'make_id',variants:'model_id',control_units:'variant_id',compatibility_rules:'variant_id'} as Record<string,string>)[group];
  setMakeChoice(group==='models'?record:null);
  const preset=group==='models'&&record?{vehicle_types:record.vehicle_types?.length===1?record.vehicle_types:category&&record.vehicle_types?.includes(category)?[category]:[]}:{}; 
  setEditing({group,row:{...blank(group),...(record&&field?{[field]:record.id}:{}),...preset}});
 };
 const openNew=()=>add(section,parent);
 const openEdit=(row:any)=>{setMakeChoice(rows.makes.find(m=>m.id===row.make_id));setEditing({group:section,row:toForm(section,row)});};
 const relations:Record<string,Group>={make_id:'makes',model_id:'models',variant_id:'variants',control_unit_id:'control_units'};
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();if(!editing||busy)return;
  if(!await confirm.ask('save',label(editing.group)+' · '+(editing.row.name||editing.row.manufacturer||editing.row.state),editing.row.record_version))return;
  setBusy(true);
  try{
   const row=serialize(editing.group,editing.row),path=`/tuning-catalog/${endpoints[editing.group]}${editing.row.id?`/${editing.row.id}`:''}`;
   await api(path,editing.row.id?'PUT':'POST',row);toast.success(editing.row.id?'Changes saved':'Created successfully');setEditing(null);if(section!==editing.group)go(editing.group,rows[section].find(x=>x.id===(editing.row.make_id||editing.row.model_id||editing.row.variant_id)));else load();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const previewImport=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setImportPreview(null);
  try{
   const content=importText.trim();
   const payload=content.startsWith('{')?JSON.parse(content):{csv:content};
   if(!payload?.csv&&(!Array.isArray(payload?.rows)||payload.rows.length<1))throw new Error('The JSON file must contain a non-empty rows array.');
   const result=await api('/tuning-catalog/vehicle-import/preview','POST',payload);
   setImportPreview(result);
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const commitImport=async()=>{
  if(!importPreview?.preview_id||!importPreview.summary?.ready)return;
  setBusy(true);
  try{
   await api('/tuning-catalog/vehicle-import/commit','POST',{preview_id:importPreview.preview_id});
   toast.success('Vehicle catalogue import completed');setImportOpen(false);setImportText('');setImportPreview(null);await load();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const openMerge=(row:any)=>{setMergeSource({group:section,row});setMergeTarget(null);setMergeTargetId('');setMergeOpen(true);};
 const commitMerge=async()=>{
  if(!mergeSource||!mergeTargetId)return;
  const target=mergeTarget;
  if(!target)return;
  const entity=({makes:'make',models:'model',variants:'variant'} as Record<string,string>)[mergeSource.group];
  setBusy(true);
  try{
   const result=await api('/tuning-catalog/vehicle-merge','POST',{entity,source_id:mergeSource.row.id,target_id:target.id,
    source_version:mergeSource.row.record_version||1,target_version:target.record_version||1});
   toast.success(`Merged into ${getLabel(mergeSource.group,target)} · ${result.variants_moved||0} variants moved`);
   setMergeOpen(false);setMergeSource(null);setMergeTargetId('');await load();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const mergeable=section==='makes'||section==='models'||section==='variants';
 const itemState=(g:Group,row:any)=>g==='compatibility_rules'?row.state:g==='control_units'?row.verification_state:row.status;
 return <section className="tuning-catalog" data-testid="tuning-vehicle-database">
  {confirm.dialog}
  <div className="tuning-catalog-intro"><div><span className="eyebrow">RTEQ · FILE SERVICES</span><h2>{el?'Βάση οχημάτων':'Vehicle database'}</h2><p>Build exact vehicle and control-unit records, then review compatibility against a file service.</p></div><div className="tuning-catalog-count"><strong>{loading?'…':failed?'—':total}</strong><span>{label(section)}</span></div></div>
  <Notice>Starter make names are catalogue selectors only. Fitment remains unconfirmed until exact evidence and lawful-catalogue approval are recorded. Prices are not quoted from this catalogue.</Notice>
  <Button type="button" variant="secondary small" onClick={()=>showQuality(!qualityOpen)}>{el?'Πληρότητα καταλόγου':'Catalogue completeness'} {qualityOpen?'−':'+'}</Button>
  {qualityOpen&&quality?.counts&&<section className="tuning-catalog-quality" data-testid="tuning-catalog-quality-report" aria-labelledby="tuning-catalog-quality-title">
   <div className="tuning-catalog-quality-heading"><div><h3 id="tuning-catalog-quality-title">Catalogue completeness</h3><p>These counts flag missing or unreviewed data. They do not confirm fitment or service approval.</p></div><small>Updated {new Date(quality.generated_at).toLocaleString()}</small></div>
   <div className="tuning-catalog-quality-grid">{[
    {key:'active_makes',label:'Active makes',target:'makes'},
    {key:'active_models',label:'Active models',target:'models'},
    {key:'active_variants',label:'Active variants',target:'variants'},
    {key:'variants_missing_model_years',label:'Variants missing model years',target:'variants'},
    {key:'variants_missing_engine_codes',label:'Variants missing engine codes',target:'variants'},
    {key:'variants_missing_fuel_types',label:'Variants missing fuel types',target:'variants'},
    {key:'variants_missing_markets',label:'Variants missing markets',target:'variants'},
    {key:'variants_needs_review',label:'Variants needing data review',target:'variants'},
    {key:'variants_confirmed_missing_evidence',label:'Confirmed variants missing evidence',target:'variants'},
    {key:'variants_without_control_units',label:'Variants without control units',target:'variants'},
    {key:'active_control_units',label:'Active control units',target:'control_units'},
    {key:'control_units_needs_review',label:'Control units needing review',target:'control_units'},
    {key:'control_units_missing_hardware_ids',label:'Control units missing hardware IDs',target:'control_units'},
    {key:'control_units_missing_software_ids',label:'Control units missing software IDs',target:'control_units'},
    {key:'compatibility_needs_review',label:'Fitment rules needing review',target:'compatibility_rules'},
    {key:'compatibility_missing_evidence',label:'Fitment rules missing evidence',target:'compatibility_rules'}
   ].map(item=><button type="button" key={item.key} className="tuning-catalog-quality-item" onClick={()=>go(item.target as Group)} data-testid={`tuning-quality-${item.key}`}><strong>{quality.counts[item.key]??0}</strong><span>{item.label}</span></button>)}</div>
  </section>}
  <EngineDirectory el={el}/>
  <Tabs items={(Object.keys(endpoints) as Group[]).map(id=>({id,label:label(id)}))} value={section} onChange={id=>go(id as Group)}/>
  <div className="tuning-catalog-toolbar">
   <input type="search" aria-label="Search catalogue" placeholder={el?'Αναζήτηση…':'Search this list…'} value={query} onChange={e=>{setQuery(e.target.value);setPage(1);}}/>
   {['makes','models'].includes(section)&&<select aria-label="Vehicle type" value={category} onChange={e=>{setCategory(e.target.value);setPage(1);}}><option value="">{el?'Όλοι οι τύποι':'All vehicle types'}</option>{types.map(t=><option key={t} value={t}>{categoryName(t,el)}</option>)}</select>}
   {parent&&<Button variant="secondary small" onClick={()=>go(section)}>{parent.name} ×</Button>}
   <Button variant="secondary small" disabled={loading||page<=1} onClick={()=>setPage(page-1)}>←</Button>
   <span>{page} / {Math.max(1,Math.ceil(total/50))}</span>
   <Button variant="secondary small" disabled={loading||page*50>=total} onClick={()=>setPage(page+1)}>→</Button>
  </div>
  <div className="tuning-catalog-toolbar">
   <div><strong>{loading?'…':failed?'—':total}</strong><span>{groupLabels[section].toLowerCase()}</span></div>
   {canManage&&<div className="tuning-catalog-toolbar-actions">
    <Button variant="secondary" data-testid="tuning-catalog-import" onClick={()=>{setImportOpen(true);setImportText('');setImportPreview(null);}}>Import catalogue JSON or CSV</Button>
    {mergeable&&mergeSource?.group===section&&<Button variant="secondary" data-testid="tuning-catalog-merge" onClick={()=>{setMergeTargetId('');setMergeOpen(true);}}>Merge selected record…</Button>}
    <Button data-testid="tuning-catalog-create" onClick={openNew}>＋ Add {groupLabels[section].replace(/s$/,'')}</Button>
   </div>}
  </div>
  {loading?<p role="status">{el?'Φόρτωση…':'Loading…'}</p>:failed?<Button onClick={load}>{el?'Ξανά':'Retry'}</Button>:rows[section].length ? <div className="tuning-record-list">
   {rows[section].map(row=><article key={row.id} data-testid={`tuning-record-${row.id}`}>
    <div className="tuning-record-main">
     <strong>{getLabel(section,row)}</strong>
     {section==='makes'&&<VehicleReference make={row.name} el={el}/>}
     {section==='models'&&<VehicleReference make={rows.makes.find(m=>m.id===row.make_id)?.name||''} model={row.name} el={el}/>}
     {['makes','models'].includes(section)&&<small>{row.vehicle_types?.length?row.vehicle_types.map((t:string)=>categoryName(t,el)).join(' · '):el?'Απαιτείται ταξινόμηση':'Classification needed'}</small>}
     <small>{section==='makes'?row.slug:section==='models'?row.slug:section==='variants'?`${row.model_year_start||'Year unknown'}–${row.model_year_end||'current'} · ${row.fuel_type||'fuel not recorded'} · ${row.verification_state||'needs_review'}${row.verified_on?' · verified '+row.verified_on:''}`:section==='control_units'?(row.hardware_ids||[]).join(' · ')||'No hardware ID recorded':row.verified_on?`Verified ${row.verified_on}`:'No verified fitment evidence'}</small>
    </div>
    {(['makes','models','variants'] as Group[]).includes(section)&&row.status==='active'&&(()=>{
     const next:Group=section==='makes'?'models':section==='models'?'variants':'control_units';
     return <div className="tuning-catalog-toolbar-actions"><Button type="button" variant="secondary small" onClick={()=>go(next,row)}>{label(next)} →</Button>
      {canManage&&<Button type="button" variant="secondary small" data-testid={'add-child-'+row.id} onClick={()=>add(next,row)}>＋ {el?label(next):groupLabels[next].replace(/s$/,'')}</Button>}</div>;
    })()}
    <Badge value={itemState(section,row)||'needs_review'}/>
    {canManage&&mergeable&&row.status!=='archived'&&<Button variant="secondary small" data-testid={`tuning-record-merge-source-${row.id}`} onClick={()=>openMerge(row)}>{mergeSource?.row.id===row.id?'Selected source':'Select to merge'}</Button>}
    {canManage&&<Button variant="secondary small" data-testid={`tuning-record-edit-${row.id}`} onClick={()=>openEdit(row)}>Edit</Button>}
   </article>)}
  </div> : <div className="tuning-record-list">
   <Empty title={`No ${groupLabels[section].toLowerCase()} yet`} detail={canManage?'Add a record to build the verified vehicle catalogue.':'Catalogue records will appear here once configured.'}/>
   {canManage&&<Button onClick={openNew}>＋ Add first record</Button>}
  </div>}
  {editing&&<Modal open onClose={()=>setEditing(null)} title={`${editing.row.id?'Edit':'Add'} ${groupLabels[editing.group].replace(/s$/,'').toLowerCase()}`} description="Changes are versioned and recorded in the catalogue audit history."><form onSubmit={save}><div className="tuning-catalog-form">{fields[editing.group].map(field=><Field key={field.key} label={field.label}>
   {relations[field.key]?<VehiclePicker key={field.key==='control_unit_id'?editing.row.variant_id:field.key} group={relations[field.key]} value={editing.row[field.key]}
    selected={(()=>{const group=relations[field.key];const row=rows[group].find(item=>item.id===editing.row[field.key])||parent;
     return row?.id===editing.row[field.key]?getLabel(group,row):undefined;})()}
    parent={field.key==='control_unit_id'?editing.row.variant_id:undefined} optional={field.key==='control_unit_id'}
    onSelect={r=>{if(field.key==='make_id')setMakeChoice(r);
     setEditing({...editing,row:{...editing.row,[field.key]:r?.id||'',...(field.key==='make_id'?{vehicle_types:r?.vehicle_types?.length===1?r.vehicle_types:[]}:{}),...(field.key==='variant_id'?{control_unit_id:''}:{})}});}}/>:
    field.type==='select'?<select required={field.key!=='control_unit_id'} value={editing.row[field.key]??''} onChange={e=>setEditing({...editing,row:{...editing.row,[field.key]:e.target.value,...(field.key==='variant_id'?{control_unit_id:''}:{})}})}><option value="">{field.key==='control_unit_id'?'Any / not specified':'— Select —'}</option>{field.options?.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select>:field.type==='multi-select'?<select multiple required value={editing.row[field.key]||[]} onChange={e=>setEditing({...editing,row:{...editing.row,[field.key]:Array.from(e.target.selectedOptions).map(o=>o.value)}})}>{field.options?.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select>:field.type==='textarea'?<textarea value={editing.row[field.key]||''} onChange={e=>setEditing({...editing,row:{...editing.row,[field.key]:e.target.value}})}/>:<input type={field.type||'text'} required={['name','slug','manufacturer'].includes(field.key)} value={editing.row[field.key]??''} onChange={e=>setEditing({...editing,row:{...editing.row,[field.key]:e.target.value}})}/>}
  </Field>)}</div><FormActions busy={busy} onClose={()=>setEditing(null)}/></form></Modal>}
  {importOpen&&<Modal open onClose={()=>{if(!busy){setImportOpen(false);setImportPreview(null);}}} title="Import vehicle catalogue" description="Preview validates duplicates and relationships first. New variants enter as Needs Review; this does not approve compatibility or service eligibility.">
   <form onSubmit={previewImport}>
    <p>CSV columns for up to 500 variants. Use commas and UTF-8. Include the existing make and model slugs when they differ from the generated names. Supply the source and its date (YYYY-MM-DD) together or leave both empty.</p>
    <p><code style={{overflowWrap:'anywhere'}}>vehicle_type,make,model,variant,make_slug,model_slug,generation,model_year_start,model_year_end,engine_code,fuel_type,power_kw,source_reference,verified_on</code></p>
    <Field label="Catalogue JSON or CSV file"><input type="file" disabled={busy} accept=".json,.csv,application/json,text/csv" onChange={async e=>{
     const file=e.target.files?.[0];if(!file)return;
     setImportPreview(null);setImportText('');
     if(file.size>1000000){toast.error('Use a catalogue file up to 1 MB.');return;}
     setBusy(true);
     try{setImportText(new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer()));}
     catch{toast.error('Choose a readable UTF-8 file.');}finally{setBusy(false);}
    }}/></Field>
    <Field label="JSON or CSV data"><textarea disabled={busy} rows={12} value={importText} onChange={e=>{setImportText(e.target.value);setImportPreview(null);}} placeholder="Paste CSV with column headers or JSON containing a rows array with make, model and variant objects."/></Field>
    <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>{setImportOpen(false);setImportPreview(null);}}>Cancel</Button><Button type="submit" disabled={busy||!importText}>{busy?'Checking…':'Preview import'}</Button></div>
   </form>
   {importPreview&&<div className="tuning-import-preview" data-testid="tuning-import-preview">
    <h3>Preview results</h3><p>{importPreview.summary.rows} rows · {importPreview.summary.makes_to_create} makes · {importPreview.summary.models_to_create} models · {importPreview.summary.variants_to_create} variants to create · {importPreview.summary.variants_already_present} already present · {importPreview.summary.errors} errors</p>
    <ol>{importPreview.rows.map((row:any)=><li key={row.row_number}>Row {row.row_number}: {row.vehicle?row.vehicle+' — ':''}{row.action}{row.errors?.length?' — '+row.errors.join('; '):''}</li>)}</ol>
    <div className="form-actions"><Button disabled={busy||!importPreview.summary.ready} onClick={commitImport}>{busy?'Importing…':'Confirm and import'}</Button></div>
   </div>}
  </Modal>}
  {mergeOpen&&mergeSource?.group===section&&<Modal open onClose={()=>{if(!busy)setMergeOpen(false);}} title={`Merge ${groupLabels[section].replace(/s$/,'').toLowerCase()}`} description="The selected source record will be archived and linked to the target. Existing file order IDs remain valid.">
   <p className="tuning-merge-warning">Choose the record to keep. Conflicting variant identities, control units, compatibility evidence or provider IDs stop the merge for review. Variant evidence is never promoted automatically.</p>
   <Field label="Keep this record"><VehiclePicker group={section} value={mergeTargetId} exclude={mergeSource.row.id} onSelect={row=>{setMergeTarget(row);setMergeTargetId(row?.id||'');}}/></Field>
   <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setMergeOpen(false)}>Cancel</Button><Button type="button" disabled={busy||!mergeTargetId} onClick={commitMerge}>{busy?'Merging…':'Merge records'}</Button></div>
  </Modal>}
 </section>;
}
