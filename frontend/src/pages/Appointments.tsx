import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {Plus,ArrowUpRight} from 'lucide-react';
import {toast} from 'sonner';
import {useResourceEffect} from '../hooks';
import {useApp} from '../context';
import {api} from '../api';
import {Badge,Button,Empty,PageHeading,Tabs} from '../components/Elements';

export default function Appointments(){
 const{t,error,user,language}=useApp();
 const[status,setStatus]=useState('scheduled'),[rows,setRows]=useState<any[]>([]),[busyId,setBusyId]=useState('');
 const formatStart=(row:any)=>new Intl.DateTimeFormat(language==='el'?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short',timeZone:row.timezone||user.timezone||undefined}).format(new Date(row.starts_at));
 const load=()=>api(`/operations/appointments?status=${status}`).then(setRows).catch(error);
 useResourceEffect(()=>{load();},[status]);
 const change=async(row:any,next:'completed'|'cancelled')=>{
  setBusyId(row.id);
  try{await api(`/operations/appointments/${row.id}`,'PATCH',{status:next,record_version:row.record_version});await load();toast.success(t('saved'));}
  catch(e){error(e);}finally{setBusyId('');}
 };
 const tabs=['scheduled','completed','cancelled'].map(key=>({id:key,label:t(key)}));
 return <>
  <PageHeading title={t('appointments')} subtitle={t('appointment_list_subtitle')} action={user.permissions.includes('support.write')?<Link className="btn" data-testid="appointments-schedule" to="/workspace?schedule_appointment=1#today-appointments"><Plus size={16}/>{t('schedule_appointment')}</Link>:undefined}/>
  <Tabs items={tabs} value={status} onChange={setStatus}/>
  {rows.length?<div className="table-wrap"><table><thead><tr>{['starts_at','customer','appointment_purpose','technician','ticket','status','actions'].map(key=><th key={key}>{t(key)}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} data-testid={`appointment-list-row-${row.id}`}><td>{formatStart(row)}</td><td><Link to={`/workspace/customers/${row.customer_id}`}>{row.customer_name}</Link></td><td>{row.purpose}<small className="appointment-duration">{row.duration_minutes} {t('minutes')} · {row.timezone}</small></td><td>{row.assigned_technician_name}</td><td>{row.ticket_id?<Link to={`/workspace/support/${row.ticket_id}`}>{row.ticket_no||row.ticket_id.slice(0,8)}<ArrowUpRight size={13}/></Link>:t('not_linked')}</td><td><Badge value={row.status}/></td><td>{row.status==='scheduled'&&user.permissions.includes('support.write')&&<div className="appointment-actions"><Button variant="secondary small" disabled={busyId===row.id} onClick={()=>change(row,'completed')}>{t('mark_completed')}</Button><Button variant="secondary small" disabled={busyId===row.id} onClick={()=>change(row,'cancelled')}>{t('cancel')}</Button></div>}</td></tr>)}</tbody></table></div>:<Empty/>}
 </>;
}
