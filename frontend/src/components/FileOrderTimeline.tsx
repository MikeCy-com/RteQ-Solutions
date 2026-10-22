import React,{useState} from 'react';
import {useParams} from 'react-router-dom';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Button} from './Elements';
import {useApp} from '../context';

type Props={history:any[];t:(key:string)=>string;showInternal?:boolean};

function FileOrderAuditHistory({orderId,t,refreshKey}:{orderId:string;t:(key:string)=>string;refreshKey:string}){
 const{error,language,user}=useApp();
 const[events,setEvents]=useState<any[]>([]),[cursor,setCursor]=useState<string|null>(null),[busy,setBusy]=useState(false);
 useResourceEffect(()=>{
  let active=true;setEvents([]);setCursor(null);setBusy(true);
  api(`/file-orders/${orderId}/history/page?limit=30`).then((page:any)=>{
   if(active){setEvents(page.items||[]);setCursor(page.next_cursor||null);}
  }).catch((e)=>{if(active)error(e);}).finally(()=>{if(active)setBusy(false);});
  return()=>{active=false;};
 },[orderId,refreshKey,user.id]);
 const loadMore=async()=>{
  if(!cursor||busy)return;
  setBusy(true);
  try{
   const page:any=await api(`/file-orders/${orderId}/history/page?limit=30&cursor=${encodeURIComponent(cursor)}`);
   setEvents(current=>[...current,...(page.items||[])]);setCursor(page.next_cursor||null);
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <section className="file-order-timeline" data-testid="file-order-audit-history">
  <h3>{t('order_audit_history')}</h3>
  {!events.length&&!busy&&<p className="muted">{t('no_records')}</p>}
  <ol>{events.map((entry:any)=><li key={entry.id}>
   <div className="file-order-timeline-heading"><strong><code>{entry.action}</code></strong><Badge value={entry.entity_type}/></div>
   <small>{entry.actor_name||t('staff')} · <time dateTime={entry.created_at}>{entry.created_at?new Date(entry.created_at).toLocaleString(language==='el'?'el-GR':'en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'—'}</time></small>
   <small>{entry.entity_type} · {entry.entity_id}</small>
  </li>)}</ol>
  {cursor&&<Button variant="secondary small" data-testid="file-order-audit-load-more" disabled={busy} onClick={loadMore}>{busy?t('loading'):t('load_more')}</Button>}
 </section>;
}

export default function FileOrderTimeline({history,t,showInternal=false}:Props){
 const{language,user}=useApp();
 const{id}=useParams();
 const events=history||[];
 const canReadAudit=showInternal&&!!user.permissions?.includes('file.read')&&!!(user.permissions?.includes('audit.read')||user.permissions?.includes('tuning.audit.read'));
 return <>
  {events.length>0&&<section className="file-order-timeline" data-testid="file-order-timeline">
   <h3>{t('order_timeline')}</h3>
   <ol>{events.map((entry:any,index:number)=>{
    const message=showInternal?entry.reason:entry.customer_message;
    return <li key={entry.id||`${entry.occurred_at||index}-${entry.to_status}`}>
     <div className="file-order-timeline-heading">
      <strong>{entry.from_status?t('status.'+entry.from_status):t('order_created')}</strong>
      <Badge value={entry.to_status}/>
     </div>
     <small>{showInternal&&entry.actor_name?`${entry.actor_name} · `:''}<time dateTime={entry.occurred_at}>{entry.occurred_at?new Date(entry.occurred_at).toLocaleString(language==='el'?'el-GR':'en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'—'}</time></small>
     {message&&<p>{message}</p>}
     {entry.customer_message&&showInternal&&entry.customer_message!==message&&<p>{entry.customer_message}</p>}
    </li>;
   })}</ol>
  </section>}
  {canReadAudit&&id&&<FileOrderAuditHistory orderId={id} t={t} refreshKey={JSON.stringify(events)}/>}
 </>;
}
