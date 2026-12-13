import React,{useRef,useState} from 'react';
import {Plus,Upload,Download,Save} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api,uploadFile,download} from '../../api';
import {CUSTOMER_DOCUMENT_EXTENSIONS,privateFileIssue} from '../../private-file-upload';
import {useResourceEffect} from '../../hooks';
import {usePendingScanRefresh} from '../../use-pending-scan-refresh';
import {Button,Modal,FormActions,Badge,DateText} from '../Elements';
import {InlineError} from '../InlineError';
import {Fields,Spec} from './RecordForm';
import {cLabel} from '../../customer360-labels';
import {MigrationReview} from './ReviewAndAlerts';
import {RelationshipHistoryPanel} from './RelationshipHistoryPanel';

const settingsSpecs:Spec[]=[{key:'status',type:'select',options:['active','inactive','suspended','blocked']},...['portal_enabled','mobile_enabled','support_enabled','file_services_enabled','wallet_enabled','notification_in_app','notification_email'].map(key=>({key,type:'checkbox'})),{key:'account_manager_id',type:'staff'},{key:'default_technician_group'},{key:'relationship_source',type:'select',options:['direct','dealer']},{key:'owner_org_id',type:'organization',required:true},{key:'reason',type:'textarea',required:true}];
export const SettingsPanel=({cid,customer,options,refresh,version,canWrite}:{cid:string;customer:any;options:any;refresh:()=>void;version:number;canWrite:boolean})=>{
 const{language}=useApp();const L=(k:string)=>cLabel(k,language);const[f,setF]=useState<any>({});const[busy,setBusy]=useState(false),[error,setError]=useState<any>(null),[review,setReview]=useState<any[]>([]);
 useResourceEffect(()=>{setF({...Object.fromEntries(settingsSpecs.map(s=>[s.key,customer[s.key]??(s.type==='checkbox'?true:s.key==='owner_org_id'?'rteq':s.key==='relationship_source'?(customer.owner_org_id==='rteq'?'direct':'dealer'):s.key==='account_manager_id'?null:'')])),reason:''});},[cid,customer.record_version]);
 useResourceEffect(()=>{if(!canWrite){setReview([]);return;}api(`/customers/${cid}/360/linked/migration`).then(setReview).catch(setError);},[cid,version,canWrite]);
 return <section><h2>{L('settings')}</h2>{canWrite?<form className="c360-settings-form" onSubmit={async e=>{e.preventDefault();setBusy(true);setError(null);try{await api(`/customers/${cid}/360/settings`,'PUT',{...f,record_version:customer.record_version});toast.success(L('save'));refresh();}catch(e){setError(e);}finally{setBusy(false);}}}>
 <InlineError id="c360-settings-error" error={error}/><Fields prefix="c360-settings" specs={settingsSpecs} f={f} setF={setF} options={{...options,staff:options.staff?.filter((p:any)=>p.roles.some((r:string)=>['admin','super_admin'].includes(r)))}}/>
 <Button disabled={busy} data-testid="c360-save-settings"><Save size={15}/>{L('save')}</Button></form>:
 <dl className="c360-settings-readonly" data-testid="c360-settings-readonly">{['status','portal_enabled','mobile_enabled','support_enabled','file_services_enabled','wallet_enabled','notification_in_app','notification_email','default_technician_group'].map(key=><div key={key}><dt>{L(key)}</dt><dd>{typeof customer[key]==='boolean'?(customer[key]?(language==='el'?'Ναι':'Yes'):(language==='el'?'Όχι':'No')):customer[key]||'—'}</dd></div>)}</dl>}
 <RelationshipHistoryPanel cid={cid} version={version}/>{canWrite&&<MigrationReview cid={cid} rows={review} tools={options.tools||[]} refresh={refresh}/>}</section>;
};
export const ConsentPanel=({cid,version,options,refresh,canWrite}:{cid:string;version:number;options:any;refresh:()=>void;canWrite:boolean})=>{
 const{language,error}=useApp();const L=(k:string)=>cLabel(k,language);const[rows,setRows]=useState<any[]>([]),[open,setOpen]=useState(false),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null),[f,setF]=useState({sender_org_id:'rteq',channel:'email',purpose:'marketing',allowed:false,source:'',evidence_reference:''});
 useResourceEffect(()=>{api(`/customers/${cid}/360/linked/consent`).then(setRows).catch(error);},[cid,version]);
 return <section><div className="c360-section-top"><h2>{L('consent')}</h2>{canWrite&&<Button data-testid="c360-add-consent" variant="secondary small" onClick={()=>setOpen(true)}><Plus size={15}/>{L('add')}</Button>}</div>{rows.length?<div className="c360-record-list">{rows.map(r=><article className="c360-record" data-testid={`c360-consent-${r.id}`} key={r.id}><strong>{r.sender_org_id} · {r.channel} · {r.purpose}</strong><Badge value={r.allowed?'active':'cancelled'}/><p>{r.source}</p><small><DateText value={r.created_at}/></small></article>)}</div>:<div className="c360-empty" data-testid="c360-consent-empty">{L('no_records')}</div>}{open&&<Modal open onClose={()=>setOpen(false)} title={L('consent')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api(`/customers/${cid}/360/consent`,'POST',f);setOpen(false);refresh();toast.success(L('save'));}catch(e){setFailure(e);}finally{setBusy(false);}}}><InlineError id="c360-consent-error" error={failure}/><Fields prefix="c360-consent" specs={[{key:'sender_org_id',type:'organization',required:true},{key:'channel',type:'select',options:['email','sms','phone','portal']},{key:'allowed',type:'checkbox'},{key:'source',required:true},{key:'evidence_reference',required:true}]} f={f} setF={setF} options={options}/><FormActions busy={busy} onClose={()=>setOpen(false)}/></form></Modal>}</section>;
};
export const DocumentsPanel=({cid,version,refresh,canWrite,vehicles=[]}:{cid:string;version:number;refresh:()=>void;canWrite:boolean;vehicles?:any[]})=>{
 const{language,error}=useApp();const L=(k:string)=>cLabel(k,language);const[rows,setRows]=useState<any[]>([]),[busy,setBusy]=useState(false),[progress,setProgress]=useState(0),[metadata,setMetadata]=useState({category:'other',visibility:'staff',vehicle_id:''});
 const uploadLock=useRef(false);
 const vehicleCategory=(category:string)=>category==='vehicle_photo'||category==='diagnostic_report';
 const updateMetadata=(next:any)=>{const linked=vehicleCategory(next.category),leavingVehicleCategory=vehicleCategory(metadata.category)&&!linked;setMetadata({...next,visibility:linked?'customer':leavingVehicleCategory?'staff':next.visibility,vehicle_id:linked?next.vehicle_id||'':''});};
 useResourceEffect(()=>{api(`/customers/${cid}/360/documents`).then(setRows).catch(error);},[cid,version]);
 usePendingScanRefresh(rows.some((asset:any)=>asset.status==='quarantined'),
  ()=>api(`/customers/${cid}/360/documents`).then(setRows),cid);
 return <section><div className="c360-section-top"><h2>{L('documents')}</h2>{canWrite&&<label className="btn secondary small c360-upload"><Upload size={15}/>{busy?`${language==='el'?'Μεταφόρτωση':'Uploading'} ${progress}%`:L('upload')}<input data-testid="c360-document-upload" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.csv" disabled={busy||(vehicleCategory(metadata.category)&&!metadata.vehicle_id)} onChange={async e=>{
   const input=e.currentTarget;const file=input.files?.[0];
   if(!file||uploadLock.current)return;
   input.value='';
   if(privateFileIssue(file,CUSTOMER_DOCUMENT_EXTENSIONS)||metadata.category==='vehicle_photo'&&!/\.(png|jpe?g|webp)$/i.test(file.name)){
    toast.error(language==='el'?'Ελέγξτε τον τύπο του αρχείου και το όριο 20 MB. Οι φωτογραφίες οχήματος πρέπει να είναι εικόνες.':'Check file type and the 20 MB limit. Vehicle photos must be images.');return;
   }
   if(vehicleCategory(metadata.category)&&!metadata.vehicle_id){
    toast.error(language==='el'?'Επιλέξτε όχημα πρώτα.':'Select a vehicle first.');return;
   }
   uploadLock.current=true;setBusy(true);setProgress(0);
   try{
    const added=await uploadFile(`/customers/${cid}/360/documents`,file,undefined,{...metadata},
     {onProgress:setProgress});
    setRows(rows=>[added,...rows.filter((row:any)=>row.id!==added.id)]);
    refresh();
    toast.success(language==='el'?'Το αρχείο αποθηκεύτηκε και περιμένει έλεγχο ασφαλείας.':'Document saved and queued for a security scan.');
   }catch(e){error(e);}
   finally{uploadLock.current=false;setBusy(false);setProgress(0);}
  }}/></label>}</div>
 {busy&&<output role="status" aria-live="polite" data-testid="c360-document-upload-progress">{progress}%</output>}
 {canWrite&&<Fields prefix="c360-document" specs={[{key:'category',type:'select',options:['invoice','credit_note','purchase','warranty','agreement','support','manual','software','payment','other','vehicle_photo','diagnostic_report']},{key:'visibility',type:'select',options:['staff','customer']},...(vehicleCategory(metadata.category)?[{key:'vehicle_id',type:'vehicle',required:true}]:[])]} f={metadata} setF={updateMetadata} options={{vehicles}} readonly={vehicleCategory(metadata.category)?['visibility']:[]}/>}
 <p className="c360-gate" data-testid="c360-document-gate">{L('document_gate')}</p>{rows.length?<div className="c360-record-list">{rows.map(r=>{const vehicle=vehicles.find(v=>v.id===r.vehicle_id);return <article className="c360-record" data-testid={`c360-document-${r.id}`} key={r.id}><strong>{r.original_filename}</strong><p>{L(r.category)} · {L(r.visibility)} · {(r.size/1024).toFixed(1)} KB</p>{vehicle&&<p data-testid={`c360-document-vehicle-${r.id}`}>{L('vehicle_id')}: {[vehicle.make,vehicle.model,vehicle.year].filter(Boolean).join(' ')}</p>}<Badge value={r.status}/>{r.status==='quarantined'&&<small>{language==='el'?'Σε αναμονή ελέγχου ασφαλείας':'Awaiting security scan'}</small>}{r.status==='rejected'&&<small>{language==='el'?'Το αρχείο απορρίφθηκε από τον έλεγχο ασφαλείας':'Rejected by security scan'}</small>}{r.status==='clean'&&<Button data-testid={`c360-document-download-${r.id}`} variant="secondary small" onClick={()=>download(`/customers/${cid}/360/documents/${r.id}/download`,r.original_filename).catch(error)}><Download size={15}/>{L('download')}</Button>}</article>;})}</div>:<div className="c360-empty" data-testid="c360-documents-empty">{L('no_records')}</div>}</section>;
};
