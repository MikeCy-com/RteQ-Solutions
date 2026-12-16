import PersonalShop from './PersonalShop';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {useResourceEffect} from '../hooks';
import {Link,useLocation} from 'react-router-dom';
import {ArrowUpRight,Plus,Clock,CheckCircle2,CalendarDays,Mail,Monitor,Users,Receipt,Headset} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {Stat,Icon,Badge,DateText,Empty,Button,Field,Modal,FormActions} from '../components/Elements';
import {businessHint} from '../business-hints';
import FileOrderNotifications from '../components/FileOrderNotifications';
import StaffNoteNotifications from '../components/StaffNoteNotifications';
import StaffSupportNotifications from '../components/StaffSupportNotifications';
import StaffOperationsOverview,{type AwayBriefing} from '../components/StaffOperationsOverview';
import '../dashboard.css';

function zonedLocalToIso(value:string,zone:string){
 const match=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
 if(!match)throw new Error('Choose an appointment date and time.');
 const target=[Number(match[1]),Number(match[2]),Number(match[3]),Number(match[4]),Number(match[5])];
 const targetMs=Date.UTC(target[0],target[1]-1,target[2],target[3],target[4]);
 const fmt=new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
 let guess=targetMs;
 for(let i=0;i<4;i++){
  const parts=Object.fromEntries(fmt.formatToParts(new Date(guess)).filter(p=>p.type!=='literal').map(p=>[p.type,Number(p.value)]));
  const shown=Date.UTC(parts.year,parts.month-1,parts.day,parts.hour,parts.minute,parts.second);
  guess+=targetMs-shown;
 }
 const check=Object.fromEntries(fmt.formatToParts(new Date(guess)).filter(p=>p.type!=='literal').map(p=>[p.type,Number(p.value)]));
 if(check.year!==target[0]||check.month!==target[1]||check.day!==target[2]||check.hour!==target[3]||check.minute!==target[4])throw new Error('This local time does not exist in the selected timezone. Choose another time.');
 const offsetMinutes=(Date.UTC(check.year,check.month-1,check.day,check.hour,check.minute,check.second)-guess)/60000;
 const offsetSign=offsetMinutes<0?'-':'+';const offset=Math.abs(offsetMinutes);
 return `${value}:00${offsetSign}${String(Math.floor(offset/60)).padStart(2,'0')}:${String(offset%60).padStart(2,'0')}`;
}


export default function Dashboard(){
 const {user}=useApp();
 const portal=/^\/portal\/?$/.test(useLocation().pathname);
 if(portal&&(user.account_type==='individual'||(user.account_type==='business'&&user.business_approval_state!=='approved')))return <PersonalShop key={user.id} overview limited/>;
 return <OperationsDashboard/>;
}

function OperationsDashboard(){
 const{user,config,language,t,local,error}=useApp();
 const location=useLocation();const portal=location.pathname.startsWith('/portal');
 const[d,setD]=useState<any>(null),[updatedAt,setUpdatedAt]=useState(''),[refreshKey,setRefreshKey]=useState(0);
 const[stale,setStale]=useState(false),[briefing,setBriefing]=useState<AwayBriefing|null>(null),
  [briefingUnavailable,setBriefingUnavailable]=useState(false),
  [chats,setChats]=useState<any[]|null>(null),[chatsUnavailable,setChatsUnavailable]=useState(false);
 const lastVisitRecorded=useRef<string|null>(null);
 const[appointmentOpen,setAppointmentOpen]=useState(false),[appointmentOptions,setAppointmentOptions]=useState<any>(null),[appointmentBusy,setAppointmentBusy]=useState(false);
 const[appointment,setAppointment]=useState({customer_id:'',assigned_technician_id:'',local_start:'',timezone:user.timezone||'Europe/Nicosia',duration_minutes:30,purpose:''});
 const has=(permission:string)=>user.permissions?.includes(permission);
 const staffUser=user.roles?.some((role:string)=>['super_admin','admin','finance','finance_manager','accountant_read_only','technician','marketing'].includes(role));
 useResourceEffect(()=>{
  let active=true,inFlight=false,errorShown=false;
  setD(null);setUpdatedAt('');setStale(false);
  const refresh=()=>{
   if(inFlight||document.visibilityState==='hidden')return;
   inFlight=true;
   api('/operations').then(data=>{if(active){setD(data);setStale(false);setUpdatedAt(new Date().toISOString());errorShown=false;}}).catch(failure=>{if(active){setStale(true);if(!errorShown){error(failure);errorShown=true;}}}).finally(()=>{inFlight=false;});
  };
  refresh();
  const timer=window.setInterval(refresh,30000);
  const onVisibility=()=>{if(document.visibilityState==='visible')refresh();};
  document.addEventListener('visibilitychange',onVisibility);
  return()=>{active=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',onVisibility);};
 },[portal,user.id,refreshKey]);
 // A dashboard visit is recorded once after the first successful load.
 // Background refreshes never advance the previous-visit checkpoint.
 useEffect(()=>{if(portal||!d||lastVisitRecorded.current===user.id)return;
  lastVisitRecorded.current=user.id;setBriefing(null);setBriefingUnavailable(false);
  api('/operations/dashboard-visit','POST').then(setBriefing)
   .catch(()=>setBriefingUnavailable(true));
 },[portal,user.id,d]);
 const livePermission=!!user.permissions?.includes('message.read')||
  (!!user.roles?.some((role:string)=>['sales_rep','sales_manager'].includes(role))&&
   !!user.permissions?.includes('sales.view'));
 useEffect(()=>{if(portal||!livePermission)return;
  let mounted=true;const load=()=>{if(document.visibilityState==='hidden')return;
   api('/staff/website-chats').then(rows=>{if(mounted){
    setChats(Array.isArray(rows)?rows:[]);setChatsUnavailable(false);
   }}).catch(()=>{if(mounted)setChatsUnavailable(true);});};
  load();const timer=window.setInterval(load,60000);
  return()=>{mounted=false;window.clearInterval(timer);};
 },[portal,livePermission,user.id]);
 const root=portal?'/portal':'/workspace';
 const fmtDate=(value:string,zone?:string)=>new Intl.DateTimeFormat(language==='el'?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short',timeZone:zone||user.timezone||undefined}).format(new Date(value));
  const openAppointment=useCallback(async()=>{
  try{
   const options=await api('/operations/appointment-options');setAppointmentOptions(options);
   setAppointment(x=>({...x,customer_id:options.customers[0]?.id||'',assigned_technician_id:options.technicians[0]?.id||'',timezone:options.timezone||user.timezone||'Europe/Nicosia'}));
   setAppointmentOpen(true);
  }catch(e){error(e);}
  },[error,user.timezone]);
  useEffect(()=>{if(new URLSearchParams(location.search).get('schedule_appointment')==='1')openAppointment();},[location.search,openAppointment]);
 const createAppointment=async(e:React.FormEvent)=>{
  e.preventDefault();setAppointmentBusy(true);
  try{
   const starts_at=zonedLocalToIso(appointment.local_start,appointment.timezone);
   const{local_start,...payload}=appointment;
   await api('/operations/appointments','POST',{...payload,starts_at});
   setAppointmentOpen(false);setRefreshKey(x=>x+1);toast.success(t('appointment_created'));
  }catch(e){error(e);}finally{setAppointmentBusy(false);}
 };
 const changeAppointment=async(row:any,status:'completed'|'cancelled')=>{
  try{await api(`/operations/appointments/${row.id}`,'PATCH',{status,record_version:row.record_version});setRefreshKey(x=>x+1);toast.success(t('saved'));}catch(e){error(e);}
 };
 const supportStates=d?.support_breakdown||{};
 const expiryWindows=[['7_days','7','expiring_within_7_days'],['30_days','30','expiring_within_30_days'],['60_days','60','expiring_within_60_days'],['90_days','90','expiring_within_90_days'],['expired_today','expired_today','expired_today']];
 const totalWork=(row:any)=>row.tickets+row.file_orders;
 const maxWork=Math.max(1,...(d?.technician_workload||[]).map(totalWork));
 return <>
  {!portal?<StaffOperationsOverview d={d} user={user} language={language} heroImage={config.brand.hero_image}
   updatedAt={updatedAt} stale={stale} briefing={briefing} briefingUnavailable={briefingUnavailable}
   chats={chats} chatsUnavailable={chatsUnavailable} has={has} onSchedule={openAppointment}/>:<>
  <section className="workspace-banner" style={{backgroundImage:`url(${config.brand.hero_image})`}}><div className="banner-shade"/><div><span className="eyebrow" data-testid="dashboard-date">{new Date().toLocaleDateString(language==='el'?'el-GR':'en-GB',{weekday:'long',day:'numeric',month:'long',year:'numeric'})}</span><h1 data-testid="dashboard-greeting">{t('welcome_back')}, {user.name.split(' ')[0]}.</h1><p data-testid="dashboard-subtitle">{t('operations_subtitle')}</p></div><div className="banner-mark" aria-hidden="true">RTEQ<span>OS</span></div></section>
  <div className="rq-overview-pair">
   {user.roles?.every((role:string)=>['customer','dealer'].includes(role))&&<PersonalShop key={user.id} overview/>}
  <div className="stats-grid">{portal?<><Stat label={t('available')} hint={businessHint('wallet_available',language)} value={d?.wallet?.available??'—'} icon="wallet" detail={t('tokens')}/><Stat label={t('open_tickets')} hint={businessHint('open_tickets',language)} value={d?.tickets??'—'} icon="headset"/><Stat label={t('tools')} hint={businessHint('registered_tools',language)} value={d?.entitlements??'—'} icon="wrench"/><Stat label={t('file_queue')} hint={businessHint('file_queue',language)} value={d?.file_orders??'—'} icon="files"/></>:<><Stat label={t('open_tickets')} hint={businessHint('open_tickets',language)} value={d?.tickets??'—'} icon="headset"/><Stat label={t('file_queue')} hint={businessHint('file_queue',language)} value={d?.file_orders??'—'} icon="files"/><Stat label={t('active_customers')} hint={businessHint('active_customers',language)} value={d?.customers??'—'} icon="users"/><Stat label={t('unread_messages')} hint={businessHint('unread_messages',language)} value={d?.messages??'—'} icon="message"/></>}</div>
  </div>
  {updatedAt&&<div className="operations-updated" data-testid="operations-updated-at" aria-live="polite">{t('last_updated')}: {new Date(updatedAt).toLocaleTimeString(language==='el'?'el-GR':'en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'})}</div>}
  {portal&&(user?.roles||[]).some((r:string)=>['customer','dealer'].includes(r))&&<FileOrderNotifications/>}
  {!portal&&has('customer.notes.read')&&<StaffNoteNotifications/>}
  {!portal&&has('support.read')&&<StaffSupportNotifications/>}
  <div className="dashboard-grid"><section className="workspace-section"><div className="section-header"><h2 data-testid="work-queue-title">{t('work_queue')}<span>{d?.tickets||0}</span></h2><Link to={`${root}/support`} data-testid="queue-view-all">{t('view_all')}<ArrowUpRight size={14}/></Link></div>{d?.recent_tickets?.length?<div className="queue-list">{d.recent_tickets.map((x:any)=><Link key={x.id} to={`${root}/support/${x.id}`} data-testid={`queue-ticket-${x.id}`}><div className="queue-icon"><Icon name="headset"/></div><div><strong>{x.subject}</strong><small>{x.ticket_no} · <DateText value={x.created_at}/></small></div><Badge value={x.status}/><ArrowUpRight size={16}/></Link>)}</div>:!d?.recent_orders?.length&&<div className="caught-up"><div><CheckCircle2 size={32} strokeWidth={1.3}/></div><h3 data-testid="caught-up-title">{t('all_caught_up')}</h3><p data-testid="caught-up-detail">{t('no_pending_work')}</p></div>}
   {d?.recent_orders?.length>0&&<><div className="section-header file-queue-header"><h2 data-testid="file-work-queue-title">{t('file_queue')}<span>{d.file_orders}</span></h2><Link to={`${root}/files`} data-testid="file-queue-view-all">{t('view_all')}<ArrowUpRight size={14}/></Link></div><div className="queue-list">{d.recent_orders.map((order:any)=><Link key={order.id} to={`${root}/files/${order.id}`} data-testid={`queue-file-order-${order.id}`}><div className="queue-icon"><Icon name="files"/></div><div><strong>{order.items?.map((item:any)=>local(item.name)).filter(Boolean).join(', ')||order.id.slice(0,8)}</strong><small><DateText value={order.created_at}/></small></div><Badge value={order.status}/><ArrowUpRight size={16}/></Link>)}</div></>}
  </section><section className="quick-actions-section"><div className="section-header"><h2 data-testid="quick-actions-heading">{t('quick_actions')}</h2><ArrowUpRight size={17}/></div>{[{key:portal?'files':'crm',icon:portal?'files':'users',url:portal?'/portal/files':'/workspace/customers'},{key:'support',icon:'headset',url:`${root}/support`},{key:portal?'wallet':'cms',icon:portal?'wallet':'globe',url:portal?'/portal/wallet':'/workspace/cms'}].filter(x=>portal||x.key!=='cms'||has('cms.write')).map((x,i)=><Link key={x.key} data-testid={`quick-action-${x.key}`} to={x.url}><span className="quick-action-number">0{i+1}</span><Icon name={x.icon} size={20}/><span>{t(x.key)}</span><ArrowUpRight size={18}/></Link>)}</section></div>

  {!portal&&has('support.read')&&<section className="activity-section operations-panel"><div className="section-header"><h2><Headset size={17}/>{t('support_today')}</h2><Link to="/workspace/support">{t('view_all')}<ArrowUpRight size={14}/></Link></div><div className="operations-kpi-grid">{[['new',supportStates.new],['unassigned',supportStates.unassigned],['waiting',supportStates.waiting],['escalated',supportStates.escalated]].map(([key,value]:any)=><Link key={key} to="/workspace/support" data-testid={`support-summary-${key}`}><strong>{value??0}</strong><span>{t(key)}</span></Link>)}</div></section>}

  {!portal&&has('remote.read')&&<section className="activity-section operations-panel"><div className="section-header"><h2><Monitor size={17}/>{t('remote_queue')}<span>{d?.remote_requests_count||0}</span></h2><Link to="/workspace/remote">{t('view_all')}<ArrowUpRight size={14}/></Link></div>{d?.remote_requests?.length?<div className="operations-row-list">{d.remote_requests.map((row:any)=><Link key={row.id} to="/workspace/remote" data-testid={`operations-remote-${row.id}`}><span><strong>{row.device_name}</strong><small>{row.ticket_no}{row.customer_name?` · ${row.customer_name}`:''}</small></span><Badge value={row.state}/><ArrowUpRight size={15}/></Link>)}</div>:<Empty/>}<p className="operations-note">{t('remote_queue_note')}</p></section>}

  {!portal&&has('message.read')&&<section className="activity-section operations-panel"><div className="section-header"><h2><Mail size={17}/>{t('communications')}</h2><Link to="/workspace/messages">{t('open_inbox')}<ArrowUpRight size={14}/></Link></div><div className="operations-communication-counts"><Link to="/workspace/messages">{t('unread_portal_messages')}<strong>{d?.messages??0}</strong></Link>{staffUser&&<Link to="/workspace/messages?tab=website">{t('website_enquiries')}<strong>{d?.website_enquiries_unread??0}</strong></Link>}</div>{d?.unread_conversations?.length>0&&<div className="operations-row-list">{d.unread_conversations.map((row:any)=><Link key={row.id} to={`/workspace/messages?conversation=${encodeURIComponent(row.id)}`} data-testid={`unread-conversation-${row.id}`}><span><strong>{row.subject}</strong><small>{row.customer_name||row.customer_id} · <DateText value={row.last_message_at||row.created_at}/></small></span><ArrowUpRight size={15}/></Link>)}</div>}{staffUser&&d?.website_enquiries?.length>0&&<div className="operations-row-list">{d.website_enquiries.map((row:any)=><Link key={row.id} to={`/workspace/messages?tab=website&enquiry=${encodeURIComponent(row.id)}`} data-testid={`unread-enquiry-${row.id}`}><span><strong>{row.subject}</strong><small>{row.name} · <DateText value={row.created_at}/></small></span><ArrowUpRight size={15}/></Link>)}</div>}</section>}

  {!portal&&staffUser&&has('finance.read')&&<section className="activity-section operations-panel"><div className="section-header"><h2><Receipt size={17}/>{t('accounting_exceptions')}</h2><Link to="/workspace/accounting">{t('view_all')}<ArrowUpRight size={14}/></Link></div><div className="operations-kpi-grid operations-kpi-grid-three">{[['overdue_invoices',d?.finance_exceptions?.overdue_invoices],['failed_payments',d?.finance_exceptions?.failed_payments],['credit_notes_awaiting_approval',d?.finance_exceptions?.credit_notes_awaiting_approval]].map(([key,value]:any)=><Link key={key} to="/workspace/accounting" data-testid={`finance-exception-${key}`}><strong>{value??0}</strong><span>{t(key)}</span></Link>)}</div></section>}

  {!portal&&staffUser&&has('customer.read')&&<section className="activity-section operations-panel"><div className="section-header"><h2><Users size={17}/>{t('recent_customers')}<span>{d?.new_customers_count||0}</span></h2><Link to="/workspace/customers">{t('view_all')}<ArrowUpRight size={14}/></Link></div>{d?.new_customers?.length?<div className="operations-row-list">{d.new_customers.map((row:any)=><Link key={row.id} to={`/workspace/customers/${row.id}`} data-testid={`new-customer-${row.id}`}><span><strong>{row.business_name}</strong><small>{t(row.sales_channel==='direct'?'direct_channel':'dealer_channel')} · <DateText value={row.created_at}/></small></span><ArrowUpRight size={15}/></Link>)}</div>:<Empty/>}</section>}

  {!portal&&staffUser&&(has('support.read')||has('file.read'))&&<section className="activity-section operations-panel"><div className="section-header"><h2><Users size={17}/>{t('technician_workload')}</h2><div className="section-actions">{has('support.read')&&<Link to="/workspace/support">{t('support')}<ArrowUpRight size={14}/></Link>}{has('file.read')&&<Link to="/workspace/files">{t('files')}<ArrowUpRight size={14}/></Link>}</div></div>{d?.technician_workload?.length?<div className="technician-workload-list">{d.technician_workload.map((row:any)=><div key={row.id} data-testid={`technician-workload-${row.id}`}><span className="technician-workload-name">{row.name}</span><div className="technician-workload-bar"><span style={{width:`${Math.max(5,totalWork(row)/maxWork*100)}%`}}/></div><strong>{totalWork(row)}</strong><small>{row.tickets} {t('tickets_short')} · {row.file_orders} {t('files_short')}</small></div>)}</div>:<Empty/>}<p className="operations-note">{t('workload_note')}</p></section>}

  {!portal&&staffUser&&has('support.read')&&<section id="today-appointments" className="activity-section operations-panel"><div className="section-header"><h2><CalendarDays size={17}/>{t('today_appointments')}<span>{d?.appointments_today||0}</span></h2><div className="section-actions"><Link to="/workspace/appointments" data-testid="appointments-view-all">{t('view_all')}<ArrowUpRight size={14}/></Link>{has('support.write')&&<Button variant="secondary" data-testid="schedule-appointment" onClick={openAppointment}><Plus size={15}/>{t('schedule_appointment')}</Button>}</div></div>{d?.appointments?.length?<div className="operations-row-list">{d.appointments.map((row:any)=><div className="appointment-row" key={row.id} data-testid={`appointment-${row.id}`}><span><strong>{fmtDate(row.starts_at,row.timezone)} · {row.customer_name}</strong><small>{row.purpose} · {row.duration_minutes} {t('minutes')} · {row.assigned_technician_name}</small></span>{has('support.write')&&<div className="appointment-actions"><Button variant="secondary small" onClick={()=>changeAppointment(row,'completed')}>{t('mark_completed')}</Button><Button variant="secondary small" onClick={()=>changeAppointment(row,'cancelled')}>{t('cancel')}</Button></div>}</div>)}</div>:<p className="operations-note">{t('no_appointments')}</p>}</section>}

  {(portal||has('licenses.read'))&&<section className="activity-section expiring-licenses-section"><div className="section-header"><h2 data-testid="expiring-licenses-heading">{t('license_expiry_overview')}</h2><Clock size={17}/></div><div className="operations-kpi-grid operations-kpi-grid-three license-expiry-kpi-grid">{expiryWindows.map(([key,window,label]:any)=>{const to=portal?`${root}/tools`:`${root}/customers?license_expiry_days=${window}`;return <Link key={key} to={to} data-testid={`license-expiry-${key}`}><strong>{d?.license_expiry_counts?.[key]??0}</strong><span>{t(label)}</span></Link>;})}</div>{d?.expiring_licenses?.length>0&&<><div className="section-header license-expiry-list-heading"><h3>{t('expiring_licenses')}</h3><span>{d.expiring_licenses.length}</span></div><div className="expiring-license-list">{d.expiring_licenses.map((item:any)=>{
   const content=<span><strong>{item.name}</strong>{item.customer_name&&<small>{item.customer_name}</small>}<small>{t('ends_at')} · <DateText value={item.ends_at}/></small></span>;
   return item.customer_visible?<Link key={item.id} to={portal?`${root}/tools`:`${root}/customers/${item.customer_id}?section=licenses`} data-testid={`expiring-license-${item.id}`}>{content}<ArrowUpRight size={16}/></Link>:<div key={item.id} className="expiring-license-entry" data-testid={`expiring-license-${item.id}`}>{content}</div>;
  })}</div></>}</section>}
  {!portal&&<section className="activity-section"><div className="section-header"><h2 data-testid="activity-heading">{t('recent_activity')}</h2><Clock size={17}/></div>{d?.activity?.length?<div className="activity-list">{d.activity.slice(0,5).map((a:any)=><div key={a.id} data-testid={`activity-${a.id}`}><span className="activity-dot"/><div><strong>{a.action.replaceAll('.',' · ').replaceAll('_',' ')}</strong><small>{a.actor_name}</small></div><DateText value={a.created_at}/></div>)}</div>:<Empty/>}</section>}

  </>}
  <Modal open={appointmentOpen} onClose={()=>setAppointmentOpen(false)} title={t('schedule_appointment')}>
   <form onSubmit={createAppointment}>
    <Field label={t('appointment_customer')}><select data-testid="appointment-customer" required value={appointment.customer_id} onChange={e=>setAppointment({...appointment,customer_id:e.target.value})}><option value="">—</option>{appointmentOptions?.customers?.map((row:any)=><option value={row.id} key={row.id}>{row.business_name}</option>)}</select></Field>
    <Field label={t('technician')}><select data-testid="appointment-technician" required value={appointment.assigned_technician_id} onChange={e=>setAppointment({...appointment,assigned_technician_id:e.target.value})}><option value="">—</option>{appointmentOptions?.technicians?.map((row:any)=><option value={row.id} key={row.id}>{row.name}</option>)}</select></Field>
    <Field label={`${t('starts_at')} (${appointment.timezone})`}><input data-testid="appointment-starts-at" type="datetime-local" required value={appointment.local_start} onChange={e=>setAppointment({...appointment,local_start:e.target.value})}/></Field>
    <Field label={t('duration')}><select data-testid="appointment-duration" value={appointment.duration_minutes} onChange={e=>setAppointment({...appointment,duration_minutes:Number(e.target.value)})}>{[15,30,45,60,90,120,180,240].map(n=><option key={n} value={n}>{n} {t('minutes')}</option>)}</select></Field>
    <Field label={t('appointment_purpose')}><input data-testid="appointment-purpose" required minLength={3} maxLength={200} value={appointment.purpose} onChange={e=>setAppointment({...appointment,purpose:e.target.value})}/></Field>
    <FormActions busy={appointmentBusy} onClose={()=>setAppointmentOpen(false)}/>
   </form>
  </Modal>
 </>;
}
