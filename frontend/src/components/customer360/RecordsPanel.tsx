import React,{useState} from 'react';
import {Plus,Pencil,History,ArrowUpRight,Trash2,RefreshCw,Pause,Play,X} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,Modal,Field,FormActions,Badge,DateText} from '../Elements';
import {InlineError} from '../InlineError';
import {cLabel} from '../../customer360-labels';

export const RecordsPanel=({cid,kind,version,canWrite,onEdit,refresh,onAssign,vehicleActions,recordActions,options={},toolFilter='',showLicences=true}:{cid:string;kind:string;version:number;canWrite:boolean;onEdit:(k:string,r?:any)=>void;refresh:()=>void;onAssign?:(tool:any)=>void;options?:any;toolFilter?:string;showLicences?:boolean;recordActions?:(row:any)=>React.ReactNode;vehicleActions?:(row:any)=>React.ReactNode})=>{
 const{language,error,user}=useApp();const L=(k:string)=>cLabel(k,language);const[rows,setRows]=useState<any[]>([]),[search,setSearch]=useState(''),[selected,setSelected]=useState<any>(null),[action,setAction]=useState<any>(null),[reason,setReason]=useState(''),[end,setEnd]=useState(''),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null),[more,setMore]=useState(false),[linked,setLinked]=useState<any[]>([]);
 const license=['updates','support-licenses','subscriptions'].includes(kind);
 const token=React.useRef(0);
 const load=(append=false)=>{
  const id=++token.current;
  return api(`/customers/${encodeURIComponent(cid)}/360/records/${kind}?skip=${append?rows.length:0}${license&&toolFilter?'&tool_id='+encodeURIComponent(toolFilter):''}`).then(r=>{if(id===token.current){setRows(append?[...rows,...r]:r);setMore(r.length===200);}}).catch(e=>{if(id===token.current)error(e);});
 };
 useResourceEffect(()=>{setSearch('');setSelected(null);setRows([]);setMore(false);load();return()=>{token.current+=1;};},[cid,kind,version,toolFilter]);
 const [linkedStatus,setLinkedStatus]=useState('loading');
 useResourceEffect(()=>{
  let live=true;
  setLinked([]);setLinkedStatus('loading');
  if(selected&&kind==='tools'&&showLicences){
   Promise.all(['updates','support-licenses','subscriptions'].map(async k=>{
    const rows:any[]=await api('/customers/'+encodeURIComponent(cid)+'/360/records/'+k+'?tool_id='+encodeURIComponent(selected.id)+'&limit=200');
    return rows.filter(r=>r.tool_id===selected.id||(k==='support-licenses'&&!r.tool_id)).map(r=>({...r,kind:k}));
   })).then(groups=>{
    if(live){setLinked(groups.flat());setLinkedStatus(groups.some(g=>g.length===200)?'limited':'ready');}
   }).catch(()=>{if(live)setLinkedStatus('failed');});
  }
  return()=>{live=false;};
 },[selected?.id,cid,kind,version,showLicences]);
 const columns=kind==='tools'?['name','brand','serial_number','internal_tool_id','purchase_date','warranty_status','update_license_status','support_license_status','last_remote_session','status']:kind==='contacts'?['name','email','phone','position']:kind==='vehicles'?['make','model','year','engine']:license?['name','tool_id','starts_at','ends_at','status']:['text','category','priority'];
 const toolName=(toolId:string|null)=>toolId?
  (options.tools||[]).find((tool:any)=>tool.id===toolId)?.name||'—':
  (language==='el'?'Όλος ο πελάτης':'Customer-wide');
 const linkedName=(row:any)=>row.tool_name||(row.device_bound?(language==='el'?'Άδεια συσκευής':'Device licence'):toolName(row.tool_id));
 const visible=rows.filter(r=>(!license||!toolFilter||r.tool_id===toolFilter||
  (kind==='support-licenses'&&!r.tool_id))&&
  JSON.stringify([...columns.map(k=>k==='tool_id'?linkedName(r):r[k]),r.serial_number]).toLowerCase().includes(search.toLowerCase()));
 return <section className="c360-records"><div className="c360-section-top"><h2 data-testid={`c360-heading-${kind}`}>{L(kind)}</h2>{canWrite&&<Button variant="secondary small" data-testid={`c360-add-${kind}`} onClick={()=>onEdit(kind)}><Plus size={15}/>{L('add')}</Button>}</div>
 <input className="c360-search" data-testid={`c360-search-${kind}`} aria-label={L('search')} placeholder={L('search')} value={search} onChange={e=>setSearch(e.target.value)}/>
 {visible.length?<div className="c360-record-list">{visible.map(r=><article className="c360-record" data-testid={`c360-${kind}-${r.id}`} key={r.id}><div className="c360-record-title"><button data-testid={`c360-open-${r.id}`} onClick={()=>setSelected(r)}><strong>{r.name||r.text||`${r.make} ${r.model}`}</strong><ArrowUpRight size={16}/></button>{r.status&&<Badge value={r.effective_status||r.status}/>}</div><dl>{columns.filter(k=>!['name','text','status'].includes(k)&&(showLicences||!['support_license_status','update_license_status'].includes(k))).map(k=><div key={k}><dt>{L(k)}</dt><dd data-testid={`c360-${r.id}-${k}`}>{k==='tool_id'?linkedName(r):k==='support_license_status'&&r[k]?<>{L(r[k])}{r.support_until&&<> · <DateText value={r.support_until}/></>}</>:k.endsWith('_at')||k.includes('date')?<DateText value={r[k]}/>:r[k]||'—'}</dd></div>)}</dl>
 {kind==='tools'&&<div className="c360-remote-inline" data-testid={`c360-tool-endpoints-${r.id}`}>{(r.remote_endpoints||[]).map((p:any)=><span key={p.id}>{p.platform} · {p.teamviewer_id} <small>{L('unknown')}</small></span>)}</div>}
 {kind==='contacts'&&user.permissions?.includes('customer.settings.write')&&r.portal_access&&<small data-testid={`c360-contact-access-${r.id}`}>{r.primary?L('primary')+' · ':''}{L(r.portal_access)}</small>}
 {kind==='notes'&&<small data-testid={`c360-note-author-${r.id}`}>{r.author_name} · <DateText value={r.created_at}/>{r.pinned?' · 📌':''}</small>}{kind==='notes'&&r.attachment_id&&<small data-testid={`c360-note-attachment-${r.id}`}>{options.documents?.find((d:any)=>d.id===r.attachment_id)?.original_filename||L('attachment_linked')}{options.documents?.some((d:any)=>d.id===r.attachment_id&&d.status==='clean')&&<Button type="button" variant="secondary small" data-testid={`c360-note-attachment-open-${r.id}`} onClick={()=>{const doc=options.documents.find((d:any)=>d.id===r.attachment_id);download(`/customers/${cid}/360/documents/${doc.id}/download`,doc.original_filename).catch(error);}}>{L('download')}</Button>}</small>}{kind==='notes'&&r.reminder_at&&<small data-testid={`c360-note-reminder-${r.id}`}>{L('reminder_at')}: <DateText value={r.reminder_at}/></small>}{kind==='notes'&&r.mention_user_id&&<small data-testid={`c360-note-mention-${r.id}`}>{L('mention_user_id')}: {options.note_staff?.find((p:any)=>p.id===r.mention_user_id)?.name||L('staff')}</small>}
 <footer>{recordActions?.(r)}{vehicleActions?.(r)}{canWrite&&<Button variant="secondary small" data-testid={`c360-edit-${r.id}`} onClick={()=>onEdit(kind,r)}><Pencil size={13}/>{L('edit')}</Button>}<Button variant="secondary small" data-testid={`c360-history-${r.id}`} onClick={()=>setSelected(r)}><History size={13}/>{L('history')}</Button>
 {license&&canWrite&&r.status!=='cancelled'&&<Button variant="secondary small" data-testid={`c360-renew-${r.id}`} onClick={()=>{setAction({row:r,action:'renew'});setReason('');setEnd('');setFailure(null);}}><RefreshCw size={13}/>{L('renew')}</Button>}
 {license&&canWrite&&<details className="c360-license-secondary-actions" data-testid={`c360-license-more-${r.id}`}>
  <summary>{language==='el'?'Άλλες ενέργειες άδειας':'Other licence actions'}</summary>
  <div>{['suspend','reactivate','cancel'].filter(a=>a==='suspend'?r.status==='active':a==='reactivate'?r.status==='suspended'&&r.effective_status!=='expired':r.status!=='cancelled').map(a=>
   <Button key={a} variant="secondary small" data-testid={`c360-${a}-${r.id}`}
    onClick={()=>{setAction({row:r,action:a});setReason('');setEnd('');setFailure(null);}}>
    {a==='suspend'?<Pause size={13}/>:a==='reactivate'?<Play size={13}/>:<X size={13}/>} {L(a)}
   </Button>)}</div>
 </details>}
 {kind==='notes'&&canWrite&&<Button variant="secondary small" data-testid={`c360-delete-note-${r.id}`} onClick={()=>{setAction({row:r,action:'delete'});setFailure(null);}}><Trash2 size={13}/>{L('remove')}</Button>}</footer></article>)}</div>:<div className="c360-empty" data-testid={`c360-empty-${kind}`}>{L('no_records')}</div>}
 {more&&<Button variant="secondary" data-testid={`c360-more-${kind}`} onClick={()=>load(true)}>{L('load_more')}</Button>}
 {selected&&<Modal open onClose={()=>setSelected(null)} title={selected.name||L(kind)}><div className="c360-detail" data-testid="c360-record-detail"><dl>{Object.entries(selected).filter(([k,v])=>!['history','remote_endpoints','id','customer_id','created_by','dedupe_key','active_key'].includes(k)&&typeof v!=='object'&&v!==''&&v!==null).map(([k,v])=><div key={k}><dt>{L(k)}</dt><dd data-testid={`c360-detail-${k}`}>{typeof v==='boolean'?(v?'✓':'—'):String(v)}</dd></div>)}</dl>
 {kind==='tools'&&<><h2>{L('remote_endpoints')}</h2>{selected.remote_endpoints?.map((e:any)=><div className="c360-endpoint-detail" data-testid={`c360-endpoint-detail-${e.id}`} key={e.id}><strong>{e.name} · {e.platform}</strong><p>{e.teamviewer_id}</p><p>{e.preparation}</p><Badge value="not_verified"/></div>)}{showLicences&&<><h2>{L('licenses')}</h2>{linked.map(r=><p data-testid={`c360-linked-license-${r.id}`} key={r.kind+r.id}>{L(r.kind)} · {r.tool_id?(language==='el'?'Αυτό το εργαλείο':'This tool'):(language==='el'?'Όλος ο πελάτης':'Customer-wide')} · {r.name} · {L(r.effective_status||r.status)} · <DateText value={r.ends_at}/></p>)}{linkedStatus==='loading'&&<p role="status">…</p>}
 {linkedStatus==='failed'&&<p role="alert">{language==='el'?'Δεν είναι διαθέσιμες οι άδειες.':'Linked licences unavailable.'}</p>}
 {linkedStatus==='limited'&&<p>{language==='el'?'Δείτε όλες τις άδειες ανά κατηγορία.':'Open the licence tabs for the full list.'}</p>}
 {linkedStatus==='ready'&&!linked.length&&<p className="c360-muted" data-testid="c360-tool-no-licenses">{language==='el'?'Δεν υπάρχει συνδεδεμένη άδεια για αυτό το εργαλείο.':'No tool-specific licence is linked to this purchased tool.'}</p>}
 </>}{onAssign&&<Button data-testid="c360-tool-assign-license" variant="secondary" onClick={()=>{onAssign(selected);setSelected(null);}}><ArrowUpRight size={14}/>{language==='el'?'Διαχείριση αδειών':'Manage licences in Licence Hub'}</Button>}</>}
 {selected.licence_events&&<><h2>{language==='el'?'Ιστορικό άδειας':'Licence history'}</h2>
 {!selected.licence_events.length&&<p>{language==='el'?'Δεν υπάρχουν καταγεγραμμένες αλλαγές.':'No recorded changes.'}</p>}
 {selected.licence_events.slice().reverse().map((entry:any,index:number)=><div className="c360-history-event" key={index}>
  <strong>{L(entry.action)}</strong><DateText value={entry.at}/>
  {entry.new_expiration&&entry.new_expiration!==entry.old_expiration&&<p><DateText value={entry.old_expiration}/> → <DateText value={entry.new_expiration}/></p>}
 </div>)}</>}
 {selected.history&&<h2>{L('history')}</h2>}{(selected.history||[]).slice().reverse().map((h:any,i:number)=><div className="c360-history-event" data-testid={`c360-record-history-${i}`} key={i}><strong>{h.action||L('edit')}</strong><span>{h.actor_name||h.actor_id} · <DateText value={h.at}/></span>{h.reason&&<p>{h.reason}</p>}{h.new_expiration&&<p><DateText value={h.old_expiration}/> → <DateText value={h.new_expiration}/></p>}</div>)}</div></Modal>}
 {action&&<Modal open onClose={()=>setAction(null)} title={L(action.action==='delete'?'remove':action.action)}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{if(action.action==='delete')await api(`/customers/${cid}/360/records/notes/${action.row.id}?record_version=${action.row.record_version}`,'DELETE');else await api(`/customers/${cid}/360/licenses/${kind}/${action.row.id}/action`,'POST',{action:action.action,reason,record_version:action.row.record_version,...(action.action==='renew'?{ends_at:end}:{})});setAction(null);refresh();toast.success(L('save'));}catch(e){setFailure(e);}finally{setBusy(false);}}}><InlineError error={failure} id="c360-action-error"/>{action.action==='delete'?<p data-testid="c360-delete-confirmation">{language==='el'?'Αφαίρεση της σημείωσης; Το ιστορικό ελέγχου διατηρείται.':'Remove this note? Its audit history will be retained.'}</p>:<><Field label={L('reason')}><textarea data-testid="c360-action-reason" required minLength={3} value={reason} onChange={e=>setReason(e.target.value)}/></Field>{action.action==='renew'&&<Field label={L('ends_at')}><input data-testid="c360-renewal-expiration" required type="date" value={end} onChange={e=>setEnd(e.target.value)}/></Field>}</>}<FormActions busy={busy} onClose={()=>setAction(null)}/></form></Modal>}
 </section>;
};
