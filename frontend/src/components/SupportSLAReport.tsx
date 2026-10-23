import React,{useState} from 'react';
import {BarChart3,RefreshCw} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Notice} from './Elements';
import './support-sla-report.css';

const localDate=(date:Date)=>`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
const initialRange=()=>{const end=new Date(),start=new Date(end);start.setDate(start.getDate()-29);return {from:localDate(start),to:localDate(end)};};
const percent=(metric:any)=>metric?.compliance_percent===null||metric?.compliance_percent===undefined?'—':`${metric.compliance_percent}%`;
const minutes=(metric:any)=>metric?.average_business_minutes===null||metric?.average_business_minutes===undefined?'—':metric.average_business_minutes;

export default function SupportSLAReport(){
 const{language,error}=useApp(),greek=language==='el';
 const[range,setRange]=useState(initialRange),[report,setReport]=useState<any>(null),[loading,setLoading]=useState(false);
 const load=()=>{setLoading(true);const params=new URLSearchParams();if(range.from)params.set('from_date',range.from);if(range.to)params.set('to_date',range.to);api(`/support/sla-report?${params.toString()}`).then(setReport).catch(error).finally(()=>setLoading(false));};
 useResourceEffect(()=>{load();},[range.from,range.to]);
 const update=(key:'from'|'to',value:string)=>setRange(old=>({...old,[key]:value}));
 const categories=greek?{technical:'Τεχνική',sales:'Πωλήσεις'}:{technical:'Technical',sales:'Sales'};
 const priorities=greek?{normal:'Κανονική',high:'Υψηλή',urgent:'Επείγουσα'}:{normal:'Normal',high:'High',urgent:'Urgent'};
 const cells=(metric:any)=><>{metric.on_time}/{metric.measured} · {percent(metric)}<small>{greek?'Μέσος χρόνος':'Avg.'}: {minutes(metric)} {greek?'εργά λεπτά':'business min'} · {greek?'Εκπρόθεσμα τώρα':'Overdue now'}: {metric.currently_overdue}</small></>;
 return <section className="detail-section support-sla-report" data-testid="support-sla-report">
  <div className="section-heading"><div><h2><BarChart3 size={19}/>{greek?'Απόδοση SLA υποστήριξης':'Support SLA performance'}</h2><p>{greek?'Συγκεντρωτικά στοιχεία μόνο· χωρίς στοιχεία πελατών.':'Aggregate results only; customer details are not included.'}</p></div><Button variant="secondary small" data-testid="support-sla-report-refresh" disabled={loading} onClick={load}><RefreshCw size={14}/>{greek?'Ανανέωση':'Refresh'}</Button></div>
  <div className="support-sla-report-filters"><label>{greek?'Από':'From'}<input data-testid="support-sla-report-from" type="date" value={range.from} onChange={e=>update('from',e.target.value)}/></label><label>{greek?'Έως':'To'}<input data-testid="support-sla-report-to" type="date" value={range.to} onChange={e=>update('to',e.target.value)}/></label></div>
  <Notice>{greek?'Οι ημερομηνίες αναφοράς είναι UTC. Η συμμόρφωση υπολογίζεται μόνο για απαντημένα ή επιλυμένα αιτήματα και οι μέσοι χρόνοι μετρούν μόνο τις ρυθμισμένες ώρες εργασίας.':'Report dates use UTC. Compliance uses only requests with a recorded response or resolution; average times count configured business minutes only.'}</Notice>
  {report&&<><div className="support-sla-report-summary"><div><small>{greek?'Αιτήματα με SLA':'Tickets with SLA'}</small><strong>{report.tickets}</strong></div><div><small>{greek?'Έγκαιρη πρώτη απάντηση':'First response on time'}</small><strong>{percent(report.first_response)}</strong><span>{report.first_response.on_time}/{report.first_response.measured}</span></div><div><small>{greek?'Μέση πρώτη απάντηση':'Average first response'}</small><strong>{minutes(report.first_response)}</strong><span>{greek?'εργά λεπτά':'business minutes'}</span></div><div><small>{greek?'Έγκαιρη επίλυση':'Resolution on time'}</small><strong>{percent(report.resolution)}</strong><span>{report.resolution.on_time}/{report.resolution.measured}</span></div><div><small>{greek?'Μέση επίλυση':'Average resolution'}</small><strong>{minutes(report.resolution)}</strong><span>{greek?'εργά λεπτά':'business minutes'}</span></div></div>
   {report.by_category_priority.length?<div className="table-wrap"><table><thead><tr><th>{greek?'Κατηγορία':'Category'}</th><th>{greek?'Προτεραιότητα':'Priority'}</th><th>{greek?'Αιτήματα':'Tickets'}</th><th>{greek?'Πρώτη απάντηση':'First response'}</th><th>{greek?'Επίλυση':'Resolution'}</th></tr></thead><tbody>{report.by_category_priority.map((row:any)=><tr key={`${row.category}:${row.priority}`} data-testid={`support-sla-report-${row.category}-${row.priority}`}><td>{(categories as any)[row.category]||row.category}</td><td>{(priorities as any)[row.priority]||row.priority}</td><td>{row.tickets}</td><td>{cells(row.first_response)}</td><td>{cells(row.resolution)}</td></tr>)}</tbody></table></div>:<p className="support-sla-report-empty">{greek?'Δεν υπάρχουν αιτήματα SLA στην επιλεγμένη περίοδο.':'No SLA tickets were found in the selected period.'}</p>}</>}
 </section>;
}
