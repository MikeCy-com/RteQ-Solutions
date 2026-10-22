import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {ArrowUpRight,UserRoundCog} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,Modal,Field,FormActions,Badge,Empty,DateText,Notice} from '../components/Elements';
import {filterTuningOrders,isSupportOnlyTuningView} from '../tuning-access';
import '../tuning-workspace.css';

export default function UnifiedFileOrderQueue(){
 const{t,error,user,local,language}=useApp();
 const[rows,setRows]=useState<any[]>([]),[technicians,setTechnicians]=useState<any[]>([]),[assignment,setAssignment]=useState<any>(null);
 const[techId,setTechId]=useState(''),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[filter,setFilter]=useState('all');
 const[cursor,setCursor]=useState<string|null>(null),[hasMore,setHasMore]=useState(false),[loadingMore,setLoadingMore]=useState(false);
 const hasTuningQueue=user.permissions?.includes('tuning.orders.read');
 const canAssign=user.permissions?.includes('tuning.orders.assign');
 const canClaim=user.roles?.includes('technician')&&user.permissions?.includes('tuning.orders.claim')&&user.permissions?.includes('tuning.files.work')&&user.permissions?.includes('file.read');
 const canOpenDetails=user.permissions?.includes('file.read');
 const supportOnly=isSupportOnlyTuningView(user.roles||[]);
 const pageUrl=(next?:string|null)=>`${hasTuningQueue?'/tuning/orders/page':'/file-orders/page'}?${new URLSearchParams({limit:'50',...(next?{cursor:next}:{})}).toString()}`;
 const load=async()=>{try{const page=await api(pageUrl());setRows(page.items||[]);setCursor(page.next_cursor||null);setHasMore(!!page.next_cursor);}catch(e){error(e);}};
 const loadMore=async()=>{if(!cursor||loadingMore)return;setLoadingMore(true);try{const page=await api(pageUrl(cursor));setRows(old=>[...old,...(page.items||[])]);setCursor(page.next_cursor||null);setHasMore(!!page.next_cursor);}catch(e){error(e);}finally{setLoadingMore(false);}};
 useResourceEffect(()=>{void load();if(canAssign)api('/tuning/technicians').then(setTechnicians).catch(error);if(hasTuningQueue){const refresh=window.setInterval(()=>{if(document.visibilityState==='visible')void load();},60_000);return()=>window.clearInterval(refresh);}},[user.id,canAssign,hasTuningQueue]);
 const visible=hasTuningQueue?filterTuningOrders(rows,filter):rows;
 const openAssignment=(row:any)=>{setAssignment(row);setTechId(row.assigned_user_id||'');setReason('');};
 const saveAssignment=async(e:React.FormEvent)=>{e.preventDefault();if(!assignment)return;setBusy(true);try{await api(`/file-orders/${assignment.id}/assign`,'POST',{technician_user_id:techId,reason});setAssignment(null);await load();toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);}};
 const claimOrder=async(row:any)=>{setBusy(true);try{await api(`/file-orders/${row.id}/claim`,'POST');await load();toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);}};
 return <>
  {supportOnly&&<Notice>{t('tuning_support_privacy_note')}</Notice>}
  {hasTuningQueue&&<div className="tuning-queue-toolbar"><div className="tuning-queue-filters">{['all','overdue','submitted','working','quality_review','revision_requested','partially_fulfilled','fulfilled'].map(value=><button key={value} type="button" className={filter===value?'selected':''} onClick={()=>setFilter(value)} data-testid={`tuning-filter-${value}`}>{value==='all'?t('all_orders'):value==='overdue'?(language==='el'?'Εκπρόθεσμα':'Overdue'):t(`status.${value}`)}</button>)}</div><span data-testid="tuning-order-count">{visible.length} {t('orders').toLowerCase()}</span></div>}
  {visible.length?<div className="table-wrap"><table><thead><tr>{(hasTuningQueue?['order_no','customer','status','assigned_technician','services','updated_at','sla_due_at','actions']:['reference','customer','vehicles','tokens','status','date','actions']).map(key=><th key={key}>{key==='sla_due_at'?(language==='el'?'Προθεσμία στόχου':'Target due'):t(key)}</th>)}</tr></thead><tbody>{visible.map(row=>{const canOpenRow=canOpenDetails&&(!hasTuningQueue||row.assigned_user_id===user.id||canAssign);return <tr key={row.id} data-testid={hasTuningQueue?`tuning-order-${row.id}`:`file-order-${row.id}`}>
   <td>{canOpenRow?<Link className="text-link mono" data-testid={hasTuningQueue?`tuning-open-${row.id}`:`open-file-order-${row.id}`} to={`/workspace/files/${row.id}`}>{row.order_no}</Link>:<span className="mono">{row.order_no}</span>}</td>
   <td>{row.customer_name||'—'}</td>
   {hasTuningQueue?<><td><Badge value={row.status}/></td><td>{row.assigned_user_name||t('unassigned')}</td><td>{row.queue_state==='unassigned'?(row.items||[]).map((item:any)=>local(item.name)).filter(Boolean).join(', '):row.service_count||row.items?.length||0}</td><td><DateText value={row.updated_at}/></td><td className={row.sla_overdue?'tuning-overdue':''}>{row.sla_due_at?<><DateText value={row.sla_due_at}/>{row.sla_overdue&&<Badge value={language==='el'?'Εκπρόθεσμο':'Overdue'}/>}</>:'—'}</td>
    <td className="tuning-order-actions">{canClaim&&row.queue_state==='unassigned'&&<Button variant="secondary small" disabled={busy} data-testid={`tuning-claim-${row.id}`} onClick={()=>claimOrder(row)}>{language==='el'?'Ανάληψη':'Claim'}</Button>}{canAssign&&['submitted','working','revision_requested','partially_fulfilled'].includes(row.status)&&<Button variant="secondary small" data-testid={`tuning-assign-${row.id}`} onClick={()=>openAssignment(row)}><UserRoundCog size={15}/>{t(row.assigned_user_id?'reassign':'assign')}</Button>}</td>
   </>:<><td>{row.vehicle}</td><td>{row.token_total}</td><td><Badge value={row.status}/></td><td><DateText value={row.created_at}/></td><td>{canOpenDetails&&<ArrowUpRight size={17}/>}</td></>}
  </tr>})}</tbody></table></div>:<Empty/>}
  {hasMore&&<div className="tuning-queue-load-more"><Button variant="secondary" data-testid="tuning-queue-load-more" disabled={loadingMore} onClick={loadMore}>{t(loadingMore?'loading':'load_more')}</Button></div>}
  <Modal open={!!assignment} onClose={()=>setAssignment(null)} title={t('assign_technician')} description={assignment?.order_no}><form onSubmit={saveAssignment}><Field label={t('technician')}><select required data-testid="tuning-assignment-technician" value={techId} onChange={e=>setTechId(e.target.value)}><option value="">—</option>{technicians.map(tech=><option key={tech.id} value={tech.id}>{tech.name}{tech.job_title?` · ${tech.job_title}`:''}</option>)}</select></Field><Field label={t('assignment_reason')}><textarea required minLength={3} maxLength={1000} data-testid="tuning-assignment-reason" value={reason} onChange={e=>setReason(e.target.value)}/></Field><FormActions busy={busy||!techId} onClose={()=>setAssignment(null)}/></form></Modal>
 </>;
}
