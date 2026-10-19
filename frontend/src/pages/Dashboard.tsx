import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {Link,useLocation} from 'react-router-dom';
import {ArrowUpRight,ArrowRight,Plus,Clock,CheckCircle2} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {Stat,Icon,Badge,DateText,Empty} from '../components/Elements';
import '../dashboard.css';
export default function Dashboard(){
 const{user,config,language,t,local,error}=useApp();const portal=useLocation().pathname.startsWith('/portal');const[d,setD]=useState<any>(null),[updatedAt,setUpdatedAt]=useState('');
 useResourceEffect(()=>{
  let active=true,inFlight=false,errorShown=false;
  setD(null);setUpdatedAt('');
  const refresh=()=>{
   if(inFlight||document.visibilityState==='hidden')return;
   inFlight=true;
   api('/operations').then(data=>{if(active){setD(data);setUpdatedAt(new Date().toISOString());errorShown=false;}}).catch(failure=>{if(active&&!errorShown){error(failure);errorShown=true;}}).finally(()=>{inFlight=false;});
  };
  refresh();
  const timer=window.setInterval(refresh,30000);
  const onVisibility=()=>{if(document.visibilityState==='visible')refresh();};
  document.addEventListener('visibilitychange',onVisibility);
  return()=>{active=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',onVisibility);};
 },[portal,user.id]);
 const root=portal?'/portal':'/workspace';
 return <><section className="workspace-banner" style={{backgroundImage:`url(${config.brand.hero_image})`}}><div className="banner-shade"/><div><span className="eyebrow" data-testid="dashboard-date">{new Date().toLocaleDateString(language==='el'?'el-GR':'en-GB',{weekday:'long',day:'numeric',month:'long',year:'numeric'})}</span><h1 data-testid="dashboard-greeting">{t('welcome_back')}, {user.name.split(' ')[0]}<span>.</span></h1><p data-testid="dashboard-subtitle">{t('operations_subtitle')}</p><Link to={`${root}/support`} className="btn small" data-testid="dashboard-support-cta">{t('support')}<ArrowUpRight size={16}/></Link></div><div className="banner-mark" aria-hidden="true">RTEQ<span>OS</span></div></section>
 <div className="stats-grid">{portal?<><Stat label={t('available')} value={d?.wallet.available??'—'} icon="wallet" detail={t('tokens')}/><Stat label={t('open_tickets')} value={d?.tickets??'—'} icon="headset"/><Stat label={t('tools')} value={d?.entitlements??'—'} icon="wrench"/><Stat label={t('file_queue')} value={d?.file_orders??'—'} icon="files"/></>:<><Stat label={t('open_tickets')} value={d?.tickets??'—'} icon="headset"/><Stat label={t('file_queue')} value={d?.file_orders??'—'} icon="files"/><Stat label={t('active_customers')} value={d?.customers??'—'} icon="users"/><Stat label={t('conversation_threads')} value={d?.messages??'—'} icon="message"/></>}</div>
 {updatedAt&&<div className="operations-updated" data-testid="operations-updated-at" aria-live="polite">{t('last_updated')}: {new Date(updatedAt).toLocaleTimeString(language==='el'?'el-GR':'en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'})}</div>}
 <div className="dashboard-grid"><section className="workspace-section"><div className="section-header"><h2 data-testid="work-queue-title">{t('work_queue')}<span>{d?.tickets||0}</span></h2><Link to={`${root}/support`} data-testid="queue-view-all">{t('view_all')}<ArrowUpRight size={14}/></Link></div>{d?.recent_tickets?.length?<div className="queue-list">{d.recent_tickets.map((x:any)=><Link key={x.id} to={`${root}/support/${x.id}`} data-testid={`queue-ticket-${x.id}`}><div className="queue-icon"><Icon name="headset"/></div><div><strong>{x.subject}</strong><small>{x.ticket_no} · <DateText value={x.created_at}/></small></div><Badge value={x.status}/><ArrowUpRight size={16}/></Link>)}</div>:!d?.recent_orders?.length&&<div className="caught-up"><div><CheckCircle2 size={32} strokeWidth={1.3}/></div><h3 data-testid="caught-up-title">{t('all_caught_up')}</h3><p data-testid="caught-up-detail">{t('no_pending_work')}</p></div>}
 {d?.recent_orders?.length>0&&<><div className="section-header file-queue-header"><h2 data-testid="file-work-queue-title">{t('file_queue')}<span>{d.file_orders}</span></h2><Link to={`${root}/files`} data-testid="file-queue-view-all">{t('view_all')}<ArrowUpRight size={14}/></Link></div><div className="queue-list">{d.recent_orders.map((order:any)=><Link key={order.id} to={`${root}/files/${order.id}`} data-testid={`queue-file-order-${order.id}`}><div className="queue-icon"><Icon name="files"/></div><div><strong>{order.items?.map((item:any)=>local(item.name)).filter(Boolean).join(', ')||order.id.slice(0,8)}</strong><small><DateText value={order.created_at}/></small></div><Badge value={order.status}/><ArrowUpRight size={16}/></Link>)}</div></>}
 </section>
 <section className="quick-actions-section"><div className="section-header"><h2 data-testid="quick-actions-heading">{t('quick_actions')}</h2><ArrowUpRight size={17}/></div>{[{key:portal?'files':'crm',icon:portal?'files':'users',url:portal?'/portal/files':'/workspace/customers'},{key:'support',icon:'headset',url:`${root}/support`},{key:portal?'wallet':'cms',icon:portal?'wallet':'globe',url:portal?'/portal/wallet':'/workspace/cms'}].filter(x=>portal||x.key!=='cms'||user.permissions.includes('cms.write')).map((x,i)=><Link key={x.key} data-testid={`quick-action-${x.key}`} to={x.url}><span className="quick-action-number">0{i+1}</span><Icon name={x.icon} size={20}/><span>{t(x.key)}</span><ArrowUpRight size={18}/></Link>)}</section></div>
 {d?.expiring_licenses?.length>0&&<section className="activity-section expiring-licenses-section"><div className="section-header"><h2 data-testid="expiring-licenses-heading">{t('expiring_licenses')}<span>{d.expiring_licenses.length}</span></h2><Clock size={17}/></div><div className="expiring-license-list">{d.expiring_licenses.map((item:any)=>{
  const content=<span><strong>{item.name}</strong>{item.customer_name&&<small>{item.customer_name}</small>}<small>{t('ends_at')} · <DateText value={item.ends_at}/></small></span>;
  return item.customer_visible?<Link key={item.id} to={portal?`${root}/tools`:`${root}/customers/${item.customer_id}?section=licenses`} data-testid={`expiring-license-${item.id}`}>{content}<ArrowUpRight size={16}/></Link>:<div key={item.id} className="expiring-license-entry" data-testid={`expiring-license-${item.id}`}>{content}</div>;
 })}</div></section>}
 {!portal&&<section className="activity-section"><div className="section-header"><h2 data-testid="activity-heading">{t('recent_activity')}</h2><Clock size={17}/></div>{d?.activity?.length?<div className="activity-list">{d.activity.slice(0,5).map((a:any)=><div key={a.id} data-testid={`activity-${a.id}`}><span className="activity-dot"/><div><strong>{a.action.replaceAll('.',' · ').replaceAll('_',' ')}</strong><small>{a.actor_name}</small></div><DateText value={a.created_at}/></div>)}</div>:<Empty/>}</section>}</>;
}
