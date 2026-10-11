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
 const{language,error}=useApp();const L=(k:string)=>cLabel(k,language);const[selected,setSelected]=useState<any>(null),[f,setF]=useState<any>({}),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null);
 return <section><h2>{L('migration')}</h2><div data-testid="c360-migration-review">{rows.length?rows.map(r=><article className="c360-record" key={r.id} data-testid={`c360-migration-${r.source_id}`}><strong>{r.source?.name||r.source_id}</strong><p>{r.kind} · {r.reason}</p><Badge value={r.state}/>{r.kind==='device'&&['pending','linking'].includes(r.state)&&<Button data-testid={`c360-map-device-${r.source_id}`} variant="secondary small" onClick={()=>{setSelected(r);setFailure(null);setF({tool_id:r.target_tool_id||null,name:r.source?.name||'',platform:['windows','android'].includes(r.source?.platform?.toLowerCase())?r.source.platform.toLowerCase():'windows',teamviewer_id:r.source?.teamviewer_id||'',device_identifier:'',preparation:'',enabled:true,reason:''});}}><Link2 size={15}/>{language==='el'?'Σύνδεση με εργαλείο':'Map to purchased tool'}</Button>}</article>):<p className="c360-muted">{L('no_records')}</p>}</div>{selected&&<Modal open onClose={()=>setSelected(null)} title={L('migration')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{const{tool_id,reason,...endpoint}=f;await api(`/customers/${cid}/360/migration/devices/${selected.source_id}`,'POST',{tool_id,reason,endpoint:{...endpoint,id:selected.source_id}});setSelected(null);refresh();toast.success(L('save'));}catch(e){setFailure(e);}finally{setBusy(false);}}}><InlineError id="c360-mapping-error" error={failure}/><Fields prefix="c360-mapping" specs={[{key:'tool_id',type:'tool',required:true},{key:'name',required:true},{key:'platform',type:'select',options:['windows','android']},{key:'teamviewer_id',required:true},{key:'device_identifier'},{key:'preparation',type:'textarea'},{key:'enabled',type:'checkbox'},{key:'reason',type:'textarea',required:true}]} f={f} setF={setF} options={{tools}}/><FormActions busy={busy} onClose={()=>setSelected(null)}/></form></Modal>}</section>;
};

export const ExpiryAlerts=({cid,version}:{cid:string;version:number})=>{
 const{language,user,error}=useApp();const[rows,setRows]=useState<any[]>([]);const load=()=>api(`/customers/${cid}/360/notifications`).then(setRows).catch(error);
 useResourceEffect(()=>{load();},[cid,version]);
 return <section className="c360-alerts"><h2>{language==='el'?'Ειδοποιήσεις λήξης':'Expiration notifications'}</h2>{rows.length?rows.map(r=><div className="c360-record" data-testid={`c360-expiry-${r.id}`} key={r.id}><strong>{r.title}</strong><p>{r.days_remaining} {language==='el'?'ημέρες μέχρι τη λήξη':'days until expiration'} · <DateText value={r.expires_at}/></p>{!r.read_by?.includes(user.id)&&<Button data-testid={`c360-read-notification-${r.id}`} variant="secondary small" onClick={()=>api(`/customers/${cid}/360/notifications/${r.id}/read`,'POST').then(load).catch(error)}><Check size={15}/>{language==='el'?'Σήμανση ως αναγνωσμένο':'Mark as read'}</Button>}</div>):<p className="c360-muted" data-testid="c360-no-expiry-notifications">{cLabel('no_records',language)}</p>}<p className="c360-muted" data-testid="c360-email-status">{language==='el'?'Email: η υπηρεσία αποστολής δεν έχει συνδεθεί.':'Email: delivery service is not connected.'}</p></section>;
};

export const FileHistory=({id}:{id:string})=>{
 const{language,error}=useApp();const[rows,setRows]=useState<any[]|null>(null);
 return <><Button variant="secondary small" data-testid={`c360-file-history-${id}`} onClick={()=>api(`/file-orders/${id}/history`).then(setRows).catch(error)}><History size={14}/>{cLabel('history',language)}</Button>{rows&&<Modal open onClose={()=>setRows(null)} title={cLabel('history',language)}><div className="c360-timeline">{rows.length?rows.map(r=><div key={r.id} data-testid={`c360-file-event-${r.id}`}><strong>{r.action}</strong><small>{r.actor_name} · {r.entity_id} · <DateText value={r.created_at}/></small></div>):<p>{cLabel('no_records',language)}</p>}</div></Modal>}</>;
};