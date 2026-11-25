import React,{useEffect,useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {Bell,ArrowUpRight} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {notificationDestination} from '../components/StaffEventBell';

export default function NotificationDetail(){
 const{language,error}=useApp(),el=language==='el';
 const id=new URLSearchParams(useLocation().search).get('event')||'';
 const[row,setRow]=useState<any>(null);
 useEffect(()=>{if(!id)return;let active=true;setRow(null);
  api('/staff/event-notifications/'+encodeURIComponent(id))
   .then(value=>{if(active)setRow(value)}).catch(error);
  return()=>{active=false};
 },[id,error]);
 const route=row?notificationDestination(row):'';
 const fallback='/workspace/notifications?event='+encodeURIComponent(id);
 return <section className="activity-section" data-testid="notification-event-detail"
  style={{maxWidth:760,margin:'20px auto',padding:25}}>
  <div style={{display:'flex',gap:15,alignItems:'center'}}><Bell size={22}/>
   <div><h1 style={{fontSize:'var(--fs-2xl)'}}>{el?'Ειδοποίηση RTEQ':'RTEQ notification'}</h1>
    <p style={{fontSize:'var(--fs-xs)',color:'var(--muted)'}}>RTEQ OS</p></div></div>
  {!id?<p>{el?'Δεν δόθηκε ειδοποίηση.':'No notification was selected.'}</p>:
   !row?<p role="status">{el?'Φόρτωση ειδοποίησης…':'Loading notification…'}</p>:<>
    <h2 style={{fontSize:'var(--fs-lg)',marginTop:24}}>{row.summary}</h2>
    <dl style={{display:'grid',gap:12,fontSize:'var(--fs-sm)',marginTop:17}}>
     <div><dt>{el?'Τύπος':'Event'}</dt><dd>{row.kind}</dd></div>
     <div><dt>{el?'Ημερομηνία':'Date'}</dt><dd>{new Date(row.created_at).toLocaleString(el?'el-CY':'en-GB')}</dd></div>
    </dl>
    {route&&route!==fallback&&<Link className="btn secondary" to={route}
     style={{display:'inline-flex',gap:9,marginTop:24}}>{el?'Άνοιγμα σχετικής εγγραφής':'Open related record'}<ArrowUpRight size={16}/></Link>}
    {route===fallback&&<p style={{fontSize:'var(--fs-xs)',color:'var(--muted)',marginTop:22}}>
     {el?'Αυτή η ειδοποίηση δεν έχει ακόμη ειδική σελίδα εγγραφής.':'This event does not yet have a separate record page.'}</p>}
   </>}
 </section>;
}
