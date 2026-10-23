import React,{useState} from 'react';
import {Clock3,Save} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Notice} from './Elements';
import './support-sla.css';

const DAYS=[['mon','Monday','Δευτέρα'],['tue','Tuesday','Τρίτη'],['wed','Wednesday','Τετάρτη'],['thu','Thursday','Πέμπτη'],['fri','Friday','Παρασκευή'],['sat','Saturday','Σάββατο'],['sun','Sunday','Κυριακή']];
const CATEGORIES=[['technical','Technical','Τεχνική'],['sales','Sales','Πωλήσεις']];
const PRIORITIES=[['normal','Normal','Κανονική'],['high','High','Υψηλή'],['urgent','Urgent','Επείγουσα']];
const emptyTargets=()=>Object.fromEntries(CATEGORIES.map(([category])=>[category,Object.fromEntries(PRIORITIES.map(([priority])=>[priority,{first_response_minutes:'',resolution_minutes:''}]))]));
const emptyPolicy=()=>({enabled:false,timezone:'',business_hours:{},holidays:[],targets:emptyTargets(),pause_resolution_when_waiting:true,record_version:0});

function formPolicy(row:any){
 const base=emptyPolicy();if(!row)return base;
 const targets=emptyTargets();
 for(const[category,priorities]of Object.entries(row.targets||{}))for(const[priority,value]of Object.entries(priorities as any)){
  if(targets[category]?.[priority])targets[category][priority]={
   first_response_minutes:String((value as any).first_response_minutes||''),
   resolution_minutes:String((value as any).resolution_minutes||'')
  };
 }
 return {...base,...row,targets,holidays:Array.isArray(row.holidays)?row.holidays:[]};
}

export default function SupportSLAPolicy(){
 const{language,error}=useApp();const greek=language==='el';
 const[policy,setPolicy]=useState<any>(emptyPolicy()),[holidayText,setHolidayText]=useState(''),[busy,setBusy]=useState(false),[loaded,setLoaded]=useState(false);
 const load=()=>api('/support/sla-policy').then((data:any)=>{setPolicy(formPolicy(data.policy?{...data.policy,record_version:data.record_version}:{record_version:data.record_version}));setHolidayText((data.policy?.holidays||[]).join('\n'));setLoaded(true);}).catch(error);
 useResourceEffect(()=>{load();},[]);
 const updateWindow=(day:string,key:'start'|'end',value:string)=>setPolicy((old:any)=>({...old,business_hours:{...old.business_hours,[day]:{...(old.business_hours[day]||{start:'',end:''}),[key]:value}}}));
 const toggleDay=(day:string,on:boolean)=>setPolicy((old:any)=>{const business_hours={...old.business_hours};if(on)business_hours[day]={start:'',end:''};else delete business_hours[day];return {...old,business_hours};});
 const updateTarget=(category:string,priority:string,key:'first_response_minutes'|'resolution_minutes',value:string)=>setPolicy((old:any)=>({...old,targets:{...old.targets,[category]:{...old.targets[category],[priority]:{...old.targets[category][priority],[key]:value}}}}));
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);
  try{
   const targets:any={};
   for(const[category,priorities]of Object.entries(policy.targets||{}))for(const[priority,target]of Object.entries(priorities as any)){
    const first=Number((target as any).first_response_minutes),resolution=Number((target as any).resolution_minutes);
    if(Number.isInteger(first)&&first>0&&Number.isInteger(resolution)&&resolution>0){targets[category]||={};targets[category][priority]={first_response_minutes:first,resolution_minutes:resolution};}
   }
   const payload={enabled:policy.enabled,timezone:policy.timezone,business_hours:policy.business_hours,
    holidays:holidayText.split(/\r?\n/).map((x:string)=>x.trim()).filter(Boolean),targets,
    pause_resolution_when_waiting:policy.pause_resolution_when_waiting,record_version:policy.record_version};
   const saved:any=await api('/support/sla-policy','PUT',payload);
   setPolicy(formPolicy({...saved,record_version:saved.record_version}));setHolidayText((saved.holidays||[]).join('\n'));
   toast.success(greek?'Αποθηκεύτηκε':'Saved');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <section className="detail-section support-sla-policy" data-testid="support-sla-policy">
  <div className="section-heading"><div><h2><Clock3 size={19}/>{greek?'Στόχοι SLA υποστήριξης':'Support service targets'}</h2><p>{greek?'Οι στόχοι προσαρτώνται στα νέα αιτήματα. Οι ήδη ανοιχτές υποθέσεις διατηρούν την αρχική τους πολιτική.':'Targets are snapshotted on new tickets. Existing tickets keep their original policy.'}</p></div></div>
  <Notice>{greek?'Δεν υπάρχουν προεπιλεγμένοι χρόνοι απόκρισης ή ωράρια. Η πολιτική δεν εφαρμόζεται αν δεν ενεργοποιηθεί ρητά.':'No response times or business hours are assumed. The policy applies only after you explicitly enable it.'}</Notice>
  {!loaded?<div className="page-loading"><span className="loader"/></div>:<form onSubmit={save}>
   <div className="form-grid">
    <Field label={greek?'Ζώνη ώρας IANA':'IANA timezone'}><input data-testid="support-sla-timezone" required value={policy.timezone} onChange={e=>setPolicy({...policy,timezone:e.target.value})} placeholder="Europe/Nicosia"/></Field>
    <label className="checkbox-label"><input data-testid="support-sla-enabled" type="checkbox" checked={!!policy.enabled} onChange={e=>setPolicy({...policy,enabled:e.target.checked})}/>{greek?'Ενεργή πολιτική':'Enable policy'}</label>
   </div>
   <h3>{greek?'Ώρες λειτουργίας':'Business hours'}</h3>
   <div className="support-sla-days">{DAYS.map(([day,en,el])=>{const window=policy.business_hours?.[day];return <div className="support-sla-day" key={day}>
    <label><input data-testid={`support-sla-day-${day}`} type="checkbox" checked={!!window} onChange={e=>toggleDay(day,e.target.checked)}/>{greek?el:en}</label>
    {window&&<><input aria-label={`${en} opening time`} data-testid={`support-sla-start-${day}`} type="time" required value={window.start||''} onChange={e=>updateWindow(day,'start',e.target.value)}/><span>–</span><input aria-label={`${en} closing time`} data-testid={`support-sla-end-${day}`} type="time" required value={window.end||''} onChange={e=>updateWindow(day,'end',e.target.value)}/></>}
   </div>;})}</div>
   <h3>{greek?'Στόχοι ανά κατηγορία και προτεραιότητα':'Targets by category and priority'}</h3>
   <div className="support-sla-targets">{CATEGORIES.map(([category,en,el])=><section key={category}><h4>{greek?el:en}</h4><div className="table-wrap"><table><thead><tr><th>{greek?'Προτεραιότητα':'Priority'}</th><th>{greek?'Πρώτη απάντηση (λεπτά εργασίας)':'First response (business minutes)'}</th><th>{greek?'Επίλυση (λεπτά εργασίας)':'Resolution (business minutes)'}</th></tr></thead><tbody>{PRIORITIES.map(([priority,pEn,pEl])=><tr key={priority}><td>{greek?pEl:pEn}</td><td><input data-testid={`support-sla-response-${category}-${priority}`} type="number" min={1} max={10080} value={policy.targets?.[category]?.[priority]?.first_response_minutes||''} onChange={e=>updateTarget(category,priority,'first_response_minutes',e.target.value)}/></td><td><input data-testid={`support-sla-resolution-${category}-${priority}`} type="number" min={1} max={43200} value={policy.targets?.[category]?.[priority]?.resolution_minutes||''} onChange={e=>updateTarget(category,priority,'resolution_minutes',e.target.value)}/></td></tr>)}</tbody></table></div></section>)}</div>
   <Field label={greek?'Αργίες (μία ημερομηνία YYYY-MM-DD ανά γραμμή)':'Holidays (one YYYY-MM-DD date per line)'}><textarea data-testid="support-sla-holidays" rows={4} value={holidayText} onChange={e=>setHolidayText(e.target.value)}/></Field>
   <label className="checkbox-label"><input data-testid="support-sla-pause-waiting" type="checkbox" checked={!!policy.pause_resolution_when_waiting} onChange={e=>setPolicy({...policy,pause_resolution_when_waiting:e.target.checked})}/>{greek?'Παύση στόχου επίλυσης όταν αναμένεται ο πελάτης':'Pause the resolution target while waiting for the customer'}</label>
   <Notice>{greek?'Η πρώτη απάντηση μετρά μόνο σε δημόσια απάντηση προσωπικού. Οι εσωτερικές σημειώσεις δεν μετρούν.':'First response is met by a public staff reply; internal notes do not count. Waiting time pauses only the resolution target when enabled.'}</Notice>
   <div className="form-actions"><Button type="submit" disabled={busy||!loaded} data-testid="support-sla-save"><Save size={15}/>{busy?(greek?'Αποθήκευση…':'Saving…'):(greek?'Αποθήκευση πολιτικής':'Save policy')}</Button></div>
  </form>}
 </section>;
}
