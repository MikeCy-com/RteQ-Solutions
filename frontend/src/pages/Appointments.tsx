import React,{useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {Plus,ArrowUpRight} from 'lucide-react';
import {toast} from 'sonner';
import {useResourceEffect} from '../hooks';
import {useApp} from '../context';
import {api} from '../api';
import {Badge,Button,Empty,PageHeading,Tabs} from '../components/Elements';
import '../event-appointment-inbox.css';

type EventRegistration={
 id:string;event_id:string;event_slug?:string;event_title:{en?:string;el?:string};
 contact:{id?:string;full_name?:string;email?:string;phone?:string;business_name?:string};
 status:string;created_at:string;session_snapshot?:{starts_at?:string;location?:{en?:string;el?:string}};
 contact_required?:boolean;unread:boolean;
};

export default function Appointments(){
 const{t,error,user,language}=useApp();
 const[params,setParams]=useSearchParams();
 const target=params.get('registration')||'';
 const[status,setStatus]=useState(target&&user.permissions?.includes('cms.write')?'event_registrations':'scheduled'),[rows,setRows]=useState<any[]>([]),[busyId,setBusyId]=useState('');
 const[eventRows,setEventRows]=useState<EventRegistration[]>([]),[opened,setOpened]=useState(''),[eventBusy,setEventBusy]=useState('');
 const greek=language==='el';
 const canViewEvents=user.permissions?.includes('cms.write');
 const formatStart=(row:any)=>new Intl.DateTimeFormat(greek?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short',timeZone:row.timezone||user.timezone||undefined}).format(new Date(row.starts_at));
 const formatEventDate=(value?:string)=>value&&!Number.isNaN(Date.parse(value))?new Intl.DateTimeFormat(greek?'el-CY':'en-GB',{dateStyle:'medium',timeStyle:'short',timeZone:'Europe/Nicosia'}).format(new Date(value)):'—';
 const load=()=>api(`/operations/appointments?status=${status}`).then(setRows).catch(error);
 const loadEvents=()=>api<EventRegistration[]>('/crm/event-registrations'+(target?'?registration_id='+encodeURIComponent(target):'')).then(items=>{setEventRows(items);if(target)setOpened(items.some(item=>item.id===target)?target:'');}).catch(error);
 useResourceEffect(()=>{if(status==='event_registrations'){if(canViewEvents)void loadEvents();}else void load();},[status,canViewEvents,target]);
 useResourceEffect(()=>{if(target&&canViewEvents)setStatus('event_registrations');},[target,canViewEvents]);
 const change=async(row:any,next:'completed'|'cancelled')=>{
  setBusyId(row.id);
  try{await api(`/operations/appointments/${row.id}`,'PATCH',{status:next,record_version:row.record_version});await load();toast.success(t('saved'));}
  catch(e){error(e);}finally{setBusyId('');}
 };
 const openEvent=async(row:EventRegistration)=>{
  setOpened(current=>current===row.id?'':row.id);
  if(!row.unread)return;
  setEventBusy(row.id);
  try{
   await api('/crm/event-registrations/'+encodeURIComponent(row.id)+'/view','POST');
   setEventRows(current=>current.map(item=>item.id===row.id?{...item,unread:false}:item));
  }catch(e){error(e);}finally{setEventBusy('');}
 };
 const tabs=[...['scheduled','completed','cancelled'].map(key=>({id:key,label:t(key)})),...(canViewEvents?[{id:'event_registrations',label:greek?'Ραντεβού εκδηλώσεων':'Event appointments'}]:[])];
 return <>
  <PageHeading title={t('appointments')} subtitle={t('appointment_list_subtitle')} action={user.permissions.includes('support.write')?<Link className="btn" data-testid="appointments-schedule" to="/workspace?schedule_appointment=1#today-appointments"><Plus size={16}/>{t('schedule_appointment')}</Link>:undefined}/>
  <Tabs items={tabs} value={status} onChange={next=>{setStatus(next);if(target)setParams({}, {replace:true});}}/>
  {status==='event_registrations'?<section className="event-appointment-inbox" data-testid="event-appointments-inbox">
    <header><h2>{greek?'Εγγραφές και ραντεβού εκδηλώσεων':'Event registrations & appointments'}</h2><p>{greek?'Οι νέες εγγραφές επισημαίνονται μέχρι να τις ανοίξετε.':'New registrations remain highlighted until you open them.'}</p>
    {target&&<button type="button" className="btn secondary small" onClick={()=>setParams({}, {replace:true})}>{greek?'Όλα τα ραντεβού':'All appointments'}</button>}
    <button type="button" className="btn secondary small" onClick={loadEvents}>{greek?'Ανανέωση':'Refresh'}</button></header>
    {canViewEvents&&eventRows.length?eventRows.map(row=><article key={row.id} className={'event-appointment-card'+(row.unread?' unread':'')} data-testid={'event-registration-'+row.id}>
       <button type="button" className="event-appointment-summary" aria-expanded={opened===row.id} disabled={eventBusy===row.id} onClick={()=>void openEvent(row)}>
        <span><strong>{row.contact?.full_name||'—'}</strong><small>{row.event_title?.[language as 'en'|'el']||row.event_title?.en||row.event_slug||'Event'} · {row.status}</small></span>
        <span>{row.session_snapshot?.location?.[language as 'en'|'el']||row.session_snapshot?.location?.en||'—'}<small>{formatEventDate(row.session_snapshot?.starts_at)}</small></span>
        {row.unread&&<span className="event-appointment-new" data-testid="new-event-registration">{greek?'ΝΕΟ':'NEW'}</span>}
        <ArrowUpRight size={17} aria-hidden="true"/>
       </button>
       {opened===row.id&&<div className="event-appointment-details">
        <p><strong>{greek?'Επικοινωνία':'Contact'}:</strong> {row.contact?.email||'—'} · {row.contact?.phone||'—'}</p>
        {row.contact?.business_name&&<p>{row.contact.business_name}</p>}
        {row.contact_required&&<p className="event-appointment-followup">{greek?'Απαιτείται ενημέρωση για αλλαγή προγράμματος':'Schedule change — personal follow-up required'}</p>}
        <small>{greek?'Υποβλήθηκε':'Submitted'}: {formatEventDate(row.created_at)}</small>
       </div>}
      </article>):<Empty/>}
   </section>:rows.length?<div className="table-wrap"><table><thead><tr>{['starts_at','customer','appointment_purpose','technician','ticket','status','actions'].map(key=><th key={key}>{t(key)}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} data-testid={`appointment-list-row-${row.id}`}><td>{formatStart(row)}</td><td><Link to={`/workspace/customers/${row.customer_id}`}>{row.customer_name}</Link></td><td>{row.purpose}<small className="appointment-duration">{row.duration_minutes} {t('minutes')} · {row.timezone}</small></td><td>{row.assigned_technician_name}</td><td>{row.ticket_id?<Link to={`/workspace/support/${row.ticket_id}`}>{row.ticket_no||row.ticket_id.slice(0,8)}<ArrowUpRight size={13}/></Link>:t('not_linked')}</td><td><Badge value={row.status}/></td><td>{row.status==='scheduled'&&user.permissions.includes('support.write')&&<div className="appointment-actions"><Button variant="secondary small" disabled={busyId===row.id} onClick={()=>change(row,'completed')}>{t('mark_completed')}</Button><Button variant="secondary small" disabled={busyId===row.id} onClick={()=>change(row,'cancelled')}>{t('cancel')}</Button></div>}</td></tr>)}</tbody></table></div>:<Empty/>}
 </>;
}
