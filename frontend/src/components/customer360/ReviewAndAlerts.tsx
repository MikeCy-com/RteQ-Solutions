import React,{useState} from 'react';
import {Link2,Check,History} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,Modal,FormActions,DateText,Badge} from '../Elements';
import {InlineError} from '../InlineError';
import {Fields} from './RecordForm';
import {cLabel} from '../../customer360-labels';

export const MigrationReview=({cid,rows,tools,refresh}:{cid:string;rows:any[];tools:any[];refresh:()=>void})=>{
 const{language,error}=useApp();const L=(k:string)=>cLabel(k,language);const[selected,setSelected]=useState<any>(null),[classification,setClassification]=useState(''),[f,setF]=useState<any>({}),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null);
 const begin=(row:any)=>{setSelected(row);setFailure(null);setClassification('');setF({tool_id:row.target_tool_id||row.source?.tool_id||null,name:row.source?.name||'',platform:['windows','android'].includes(row.source?.platform?.toLowerCase())?row.source.platform.toLowerCase():'windows',teamviewer_id:row.source?.teamviewer_id||'',device_identifier:'',preparation:'',enabled:true,reason:''});};
 const submit=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setBusy(true);setFailure(null);try{
  if(selected.kind==='device'){const{tool_id,reason,...endpoint}=f;await api(`/customers/${cid}/360/migration/devices/${selected.source_id}`,'POST',{tool_id,reason,endpoint:{...endpoint,id:selected.source_id}});}
  else{await api(`/customers/${cid}/360/migration/licenses/${selected.source_id}`,'POST',{classification,tool_id:classification==='updates'?f.tool_id:null,reason:f.reason});}
  setSelected(null);refresh();toast.success(L('save'));
 }catch(e){setFailure(e);}finally{setBusy(false);}};
 return <section><h2>{L('migration')}</h2><div data-testid="c360-migration-review">{rows.length?rows.map(r=><article className="c360-record" key={r.id} data-testid={`c360-migration-${r.source_id}`}><strong>{r.source?.name||r.source_id}</strong><p>{r.kind==='license'&&r.source?.type?`${r.kind} · ${r.source.type} · ${r.reason}`:`${r.kind} · ${r.reason}`}</p><Badge value={r.state}/>{r.kind==='device'&&['pending','linking'].includes(r.state)&&<Button data-testid={`c360-map-device-${r.source_id}`} variant="secondary small" onClick={()=>begin(r)}><Link2 size={15}/>{L('map_to_tool')}</Button>}{r.kind==='license'&&['pending','classifying'].includes(r.state)&&<Button data-testid={`c360-classify-license-${r.source_id}`} variant="secondary small" onClick={()=>begin(r)}><Check size={15}/>{L('classify_license')}</Button>}</article>):<p className="c360-muted">{L('no_records')}</p>}</div>{selected&&<Modal open onClose={()=>setSelected(null)} title={L('migration')}><form onSubmit={submit}><InlineError id="c360-mapping-error" error={failure}/>{selected.kind==='license'?<>
  <Fields prefix="c360-classification" specs={[{key:'reason',type:'textarea',required:true}]} f={f} setF={setF}/>
  <div className="form-grid"><label className="field"><span>{L('classification')} *</span><select data-testid="c360-classification-kind" required value={classification} onChange={e=>setClassification(e.target.value)}><option value="">{L('select_classification')}</option>{['updates','support-licenses','subscriptions'].map(k=><option key={k} value={k}>{L(k)}</option>)}</select></label></div>
  {classification==='updates'&&<Fields prefix="c360-classification" specs={[{key:'tool_id',type:'tool',required:true}]} f={f} setF={setF} options={{tools}}/>}
 </>:<Fields prefix="c360-mapping" specs={[{key:'tool_id',type:'tool',required:true},{key:'name',required:true},{key:'platform',type:'select',options:['windows','android']},{key:'teamviewer_id',required:true},{key:'device_identifier'},{key:'preparation',type:'textarea'},{key:'enabled',type:'checkbox'},{key:'reason',type:'textarea',required:true}]} f={f} setF={setF} options={{tools}}/>}<FormActions busy={busy} onClose={()=>setSelected(null)}/></form></Modal>}</section>;
};

export const ExpiryAlerts=({cid,version}:{cid:string;version:number})=>{
 const{language,user,error}=useApp();const[rows,setRows]=useState<any[]>([]);const load=()=>api(`/customers/${cid}/360/notifications`).then(setRows).catch(error);
 useResourceEffect(()=>{load();},[cid,version]);
 return <section className="c360-alerts"><h2>{language==='el'?'Ειδοποιήσεις λήξης':'Expiration notifications'}</h2>{rows.length?rows.map(r=><div className="c360-record" data-testid={`c360-expiry-${r.id}`} key={r.id}><strong>{r.title}</strong><p>{r.days_remaining} {language==='el'?'ημέρες μέχρι τη λήξη':'days until expiration'} · <DateText value={r.expires_at}/></p>{!r.read_by?.includes(user.id)&&<Button data-testid={`c360-read-notification-${r.id}`} variant="secondary small" onClick={()=>api(`/customers/${cid}/360/notifications/${r.id}/read`,'POST').then(load).catch(error)}><Check size={15}/>{language==='el'?'Σήμανση ως αναγνωσμένο':'Mark as read'}</Button>}</div>):<p className="c360-muted" data-testid="c360-no-expiry-notifications">{cLabel('no_records',language)}</p>}<p className="c360-muted" data-testid="c360-email-status">{language==='el'?'Οι ειδοποιήσεις email αποστέλλονται σε επιβεβαιωμένους χρήστες πύλης που έχουν επιλέξει αυτή την υπηρεσία.':'Email notices go to verified portal users who have opted in.'}</p></section>;
};

export const FileHistory=({id}:{id:string})=>{
 const{language,error}=useApp();const[rows,setRows]=useState<any[]|null>(null);
 return <><Button variant="secondary small" data-testid={`c360-file-history-${id}`} onClick={()=>api(`/file-orders/${id}/history`).then(setRows).catch(error)}><History size={14}/>{cLabel('history',language)}</Button>{rows&&<Modal open onClose={()=>setRows(null)} title={cLabel('history',language)}><div className="c360-timeline">{rows.length?rows.map(r=><div key={r.id} data-testid={`c360-file-event-${r.id}`}><strong>{r.action}</strong><small>{r.actor_name} · {r.entity_id} · <DateText value={r.created_at}/></small></div>):<p>{cLabel('no_records',language)}</p>}</div></Modal>}</>;
};
