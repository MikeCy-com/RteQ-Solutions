import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Modal,Notice} from './Elements';
import {RecordsPanel} from './customer360/RecordsPanel';
import './garage.css';

const states=['planned','working','waiting','completed','cancelled'];
const stateName=(s:string,el:boolean)=>el?['Προγραμματισμένο','Σε εξέλιξη','Αναμονή','Ολοκληρωμένο','Ακυρωμένο'][states.indexOf(s)]:s;
const jobFields=['title','branch','technician','work','due','mileage_km','status','record_version'];
export function jobPayload(form:any){
 return Object.fromEntries(jobFields.map(key=>[key,key==='due'?form.due||null:key==='mileage_km'?(form[key]===''||form[key]==null?null:Number(form[key])):form[key]]));
}
function useQueue(path:string,version:number){
 const [reply,setReply]=useState<any>(null);
 useEffect(()=>{
  let active=true;setReply(null);
  if(!path)return;
  api(path).then(value=>{if(active)setReply({path,value});}).catch(()=>{if(active)setReply({path,failed:true});});
  return ()=>{active=false;};
 },[path,version]);
 return reply?.path===path?reply:null;
}
export function Renewals({cid}:{cid:string}){
 const el=useApp().language==='el';
 const [days,setDays]=useState('30');
 const result=useQueue('/garage/'+encodeURIComponent(cid)+'/renewals?days='+days,0);
 const list=result?.value;
 return <section className="garage-box" data-testid="renewals">
  <header><h2>{el?'Ανανεώσεις':'Renewals'}</h2>
   <select aria-label={el?'Περίοδος':'Reminder window'} value={days} onChange={event=>setDays(event.target.value)}>
    {['7','30','60','90'].map(n=><option key={n} value={n}>{el?'Επόμενες':'Next'} {n} {el?'ημέρες':'days'}</option>)}
   </select></header>
  <small>{el?'Περιλαμβάνονται λήξεις των τελευταίων 90 ημερών.':'Includes licences expired in the last 90 days.'}</small>
  {result?.failed?<Notice>{el?'Δεν είναι διαθέσιμες οι ανανεώσεις.':'Renewals unavailable for this account.'}</Notice>:!list?<p role="status">…</p>:
   list.items?.length?list.items.map((row:any)=><article key={row.kind+row.id}>
    <span><strong>{row.name}</strong> · {row.state==='expired'?(el?'Έληξε':'Expired'):(el?'Λήγει':'Expires')} {row.ends_at.slice(0,10)}</span>
    <Link className="text-link" to="/portal/support/new" state={{cid,renewal:{id:row.id,kind:row.kind}}}>{el?'Αίτηση ανανέωσης':'Request renewal'} →</Link>
   </article>):<p>{el?'Δεν υπάρχουν ανανεώσεις για αυτή την περίοδο.':'No renewals in this period.'}</p>}
  {list?.truncated&&<small>{el?'Πρώτες 200 εγγραφές':'Showing the first 200 matches'}</small>}
 </section>;
}

export default function Garage({cid,version,onEdit,refresh}:{cid:string;version:number;onEdit:(kind:string,row?:any)=>void;refresh:()=>void}){
 const {language,error}=useApp();const el=language==='el',tr=(en:string,gr:string)=>el?gr:en;
 const [vehicle,setVehicle]=useState<any>(null),[form,setForm]=useState<any>(null),[busy,setBusy]=useState(false);
 const base='/garage/'+encodeURIComponent(cid);
 const status=useQueue(base+'/overview',version);
 const path=vehicle?base+'/vehicles/'+encodeURIComponent(vehicle.id):'';
 const history=useQueue(path,version);
 const canEdit=!!status?.value?.can_write;
 const [branch,setBranch]=useState('');
 const jobs:any[]=status?.value?.open_jobs||[];
 const branches=Array.from(new Set<string>(jobs.map(j=>j.branch).filter(Boolean)));
 const showJob=(job:any)=><article key={job.id}>
  <span><strong>{job.title}</strong> · {stateName(job.status,el)}<br/>
   <small>{[job.branch,job.technician,job.due].filter(Boolean).join(' · ')}</small>
   {job.due&&job.due<new Date().toISOString().slice(0,10)&&!['completed','cancelled'].includes(job.status)&&<strong className="garage-overdue"> · {tr('Overdue','Εκπρόθεσμο')}</strong>}
  </span>
  <Button type="button" variant="secondary small" onClick={()=>{if(!vehicle)setVehicle({id:job.vehicle_id});setForm(job);}}>{tr('Job card','Καρτέλα εργασίας')}</Button>
 </article>;
 const save=async(event:React.FormEvent)=>{
  event.preventDefault();if(!canEdit||busy)return;
  setBusy(true);
  try{
   await api(path+'/jobs'+(form.id?'/'+encodeURIComponent(form.id):''),form.id?'PUT':'POST',jobPayload(form));
   setForm(null);refresh();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const detail=history?.value;
 return <>
  <section className="garage-box">
   <header><h2>{tr('Open workshop jobs','Ανοιχτές εργασίες συνεργείου')}</h2>
    {branches.length>0&&<select aria-label={tr('Branch','Παράρτημα')} value={branch} onChange={event=>setBranch(event.target.value)}>
     <option value="">{tr('All branches','Όλα τα παραρτήματα')}</option>{branches.map(b=><option key={b}>{b}</option>)}</select>}
   </header>
   {status?.failed?<Notice>{tr('Job list unavailable. Check workshop access.','Ελέγξτε την πρόσβαση συνεργείου.')}</Notice>:!status?<span role="status">…</span>:
    jobs.length?<><small>{tr('Up to 30 open jobs · Open a vehicle for its history.','Έως 30 εργασίες · Ανοίξτε ένα όχημα για το ιστορικό του.')}</small>{jobs.filter(j=>!branch||branch===j.branch).map(showJob)}</>:
    <p>{tr('Open a vehicle below to see its history or add a job.','Ανοίξτε ένα όχημα για ιστορικό ή προσθήκη εργασίας.')}</p>}
  </section>
  <RecordsPanel cid={cid} kind="vehicles" version={version} canWrite={canEdit} onEdit={onEdit} refresh={refresh}
   vehicleActions={row=><Button variant="secondary small" onClick={()=>setVehicle(row)}>{tr('Jobs & service history','Εργασίες και ιστορικό')}</Button>}/>
  {vehicle&&<Modal open onClose={()=>{if(!busy){if(form)setForm(null);else setVehicle(null);}}}
    title={form?tr('Workshop job card','Καρτέλα εργασίας'):[vehicle.make,vehicle.model,vehicle.year].filter(Boolean).join(' ')||tr('Vehicle history','Ιστορικό οχήματος')}>
   {form?<form onSubmit={save}><fieldset disabled={busy||!canEdit} className="form-grid">
    <Field label={tr('Job title','Τίτλος')}><input required minLength={2} maxLength={150} value={form.title||''} onChange={e=>setForm({...form,title:e.target.value})}/></Field>
    <Field label={tr('Status','Κατάσταση')}><select value={form.status} onChange={e=>setForm({...form,status:e.target.value})}>{states.map(s=><option key={s} value={s}>{stateName(s,el)}</option>)}</select></Field>
    <Field label={tr('Branch','Παράρτημα')}><input maxLength={80} value={form.branch||''} onChange={e=>setForm({...form,branch:e.target.value})}/></Field>
    <Field label={tr('Technician name','Όνομα τεχνικού')}><input maxLength={80} value={form.technician||''} onChange={e=>setForm({...form,technician:e.target.value})}/></Field>
    <Field label={tr('Due date','Προθεσμία')}><input type="date" value={form.due||''} onChange={e=>setForm({...form,due:e.target.value})}/></Field>
    <Field label="km"><input type="number" min={0} max={2000000} value={form.mileage_km??''} onChange={e=>setForm({...form,mileage_km:e.target.value})}/></Field>
    <Field label={tr('Work visible to this workshop','Εργασία ορατή στο συνεργείο')}><textarea maxLength={1500} value={form.work||''} onChange={e=>setForm({...form,work:e.target.value})}/></Field>
   </fieldset><div className="form-actions"><Button type="button" disabled={busy} variant="secondary" onClick={()=>setForm(null)}>{tr('Back','Πίσω')}</Button>
    {canEdit&&<Button type="submit" disabled={busy}>{tr('Save job','Αποθήκευση')}</Button>}</div></form>:
    history?.failed?<Notice>{tr('History unavailable','Μη διαθέσιμο ιστορικό')}</Notice>:!detail?<span role="status">…</span>:
    <div className="garage-box">
     <header>{canEdit&&<Button type="button" onClick={()=>setForm({status:'planned',branch,mileage_km:vehicle.mileage_km})}>＋ {tr('Add job','Νέα εργασία')}</Button>}
      {detail.tickets&&<Link className="text-link" to="/portal/support/new" state={{cid,vehicleId:vehicle.id}}>{tr('Request support','Αίτημα υποστήριξης')}</Link>}
      {detail.orders&&<Link className="text-link" to="/portal/files" state={{cid,vehicleId:vehicle.id}}>{tr('Request file service','Υπηρεσίες αρχείων')}</Link>}
     </header>
     <h3>{tr('Latest jobs','Πρόσφατες εργασίες')}</h3>{detail.jobs.map(showJob)}
     {detail.tools?.map((t:any)=><article key={t.id}><b>{t.name}</b><span>{detail.licences?.filter((l:any)=>l.tool_id===t.id).map((l:any)=>l.name+' · '+l.ends_at?.slice(0,10)).join(', ')}</span></article>)}
     {detail.tickets&&<h3>{tr('Recent support','Πρόσφατη υποστήριξη')}</h3>}
     {detail.tickets?.map((t:any)=><article key={t.id}><Link to={'/portal/support/'+t.id}>{t.ticket_no}</Link>{t.status} · {t.created_at?.slice(0,10)}</article>)}
     {detail.orders&&<h3>{tr('File services','Υπηρεσίες αρχείων')}</h3>}
     {detail.orders?.map((o:any)=><article key={o.id}><Link to={'/portal/files/'+o.id}>{o.order_no}</Link>{o.status} · {o.created_at?.slice(0,10)}</article>)}
    </div>}
  </Modal>}
 </>;
}
