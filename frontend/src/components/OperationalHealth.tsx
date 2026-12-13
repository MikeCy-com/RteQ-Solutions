import React,{useEffect,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {Activity,RefreshCw} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {Button} from './Elements';
import './operational-health.css';

type Service={status:string;backend?:string};
type Queue={count:number;oldest_at?:string|null;status?:'attention'|'normal'};
export type OperationalSnapshot={
 generated_at:string;
 services:{storage:Service;scanner:Service;email:Service};
 counters:{api_errors_5m:number;auth_failures_10m:number;failed_payment_events:number;failed_file_scans:number};
 queues:Record<string,Queue>;
};

const QUEUES=[
 {key:'email',en:'Email delivery',el:'Παράδοση email',path:'/workspace/settings?tab=integrations&integration=email_outbox'},
 {key:'ai',en:'AI outbox',el:'Ουρά AI',path:'/workspace/settings?tab=integrations&integration=ai_outbox'},
 {key:'file_scans',en:'File scans',el:'Έλεγχοι αρχείων',path:'/workspace/settings?tab=integrations&integration=file_scans'},
 {key:'report_exports',en:'Report exports',el:'Εξαγωγές αναφορών',path:'/workspace/reports'},
 {key:'payment_webhooks',en:'Payment webhooks',el:'Ειδοποιήσεις πληρωμών',path:'/workspace/payments'},
] as const;

function formatTime(value?:string|null,language='en'){
 if(!value)return '—';
 const date=new Date(value);
 return Number.isNaN(date.getTime())?'—':date.toLocaleString(language==='el'?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short'});
}

export default function OperationalHealth({compact=false}:{compact?:boolean}={}){
 const{language}=useApp();
 const el=language==='el';
 const[status,setStatus]=useState<OperationalSnapshot|null>(null);
 const[loading,setLoading]=useState(false);
 const[failure,setFailure]=useState(false);
 const alive=useRef(false),inFlight=useRef(false);
 const load=async()=>{
  if(inFlight.current)return;
  inFlight.current=true;
  if(alive.current)setLoading(true);
  try{
   const result=await api<OperationalSnapshot>('/admin/operational-health');
   if(alive.current){setStatus(result);setFailure(false);}
  }catch{
   // Retain the last verified snapshot, visibly marked stale; never
   // misrepresent a failed diagnostic refresh as a healthy service.
   if(alive.current)setFailure(true);
  }finally{
   inFlight.current=false;
   if(alive.current)setLoading(false);
  }
 };
 useEffect(()=>{
  alive.current=true;
  void load();
  const timer=window.setInterval(()=>{
   if(document.visibilityState!=='hidden')void load();
  },30000);
  return()=>{alive.current=false;window.clearInterval(timer);};
  // The loading callback only uses stable state setters and refs.
  // eslint-disable-next-line react-hooks/exhaustive-deps
 },[]);
 const label=(en:string,greek:string)=>el?greek:en;
 const values=[
  {key:'storage',en:'Private media storage',el:'Ιδιωτικός χώρος αρχείων'},
  {key:'scanner',en:'Malware scanner',el:'Έλεγχος ασφαλείας αρχείων'},
  {key:'email',en:'Email configuration',el:'Ρυθμίσεις email'},
 ] as const;
 const counters=[
  {key:'api_errors_5m',en:'API errors · 5 min',el:'Σφάλματα API · 5 λεπτά'},
  {key:'auth_failures_10m',en:'Login/MFA failures · 10 min',el:'Αποτυχίες σύνδεσης · 10 λεπτά'},
  {key:'failed_payment_events',en:'Failed payment events',el:'Αποτυχημένα συμβάντα πληρωμών'},
  {key:'failed_file_scans',en:'Failed file scans',el:'Αποτυχημένοι έλεγχοι αρχείων'},
 ] as const;
 const stateLabel=(state:string)=>({
  ready:label('Ready','Έτοιμο'),
  available:label('Available','Διαθέσιμο'),
  configured:label('Configured (not delivery-tested)','Ρυθμισμένο (χωρίς δοκιμή παράδοσης)'),
  unverified:label('External storage · not verified','Εξωτερικός χώρος · μη επαληθευμένος'),
  unavailable:label('Unavailable','Μη διαθέσιμο'),
  unconfigured:label('Not configured','Δεν έχει ρυθμιστεί'),
 } as Record<string,string>)[state]||state;
 return <section className="detail-section operational-health" data-testid="operational-health">
  <header className="operational-health-heading">
   <div><h2><Activity size={20}/>{label('System health','Κατάσταση συστήματος')}</h2>
    <p>{label('Live aggregate diagnostics. Credentials, customer records and private filenames are excluded.',
     'Συνολικοί έλεγχοι κατάστασης. Δεν εμφανίζονται διαπιστευτήρια, στοιχεία πελατών ή ιδιωτικά ονόματα αρχείων.')}</p></div>
   <Button type="button" variant="secondary small" onClick={()=>void load()} disabled={loading}
    data-testid="operational-health-refresh"><RefreshCw size={15}/>{label('Refresh','Ανανέωση')}</Button>
  </header>
  {failure&&<p role="alert" className="operational-health-warning" data-testid="operational-health-failure">
   {label('Health checks could not be refreshed. Existing figures may be outdated.',
          'Η ανανέωση απέτυχε. Τα εμφανιζόμενα στοιχεία ενδέχεται να είναι παλιά.')}</p>}
  {!status?<p role="status">{loading?label('Checking services…','Έλεγχος υπηρεσιών…'):label('No health data available.','Δεν υπάρχουν διαθέσιμα στοιχεία.')}</p>:
  <>
   <div className="operational-health-services">
    {values.map(item=>{
     const value=status.services?.[item.key]||{status:'unavailable'};
     return <article key={item.key} data-testid={'operational-health-service-'+item.key}>
      <strong>{el?item.el:item.en}</strong>
      <span className={'operational-health-state operational-health-state-'+value.status}>{stateLabel(value.status)}</span>
      {value.backend&&<small>{label('Storage type','Τύπος αποθήκευσης')}: {value.backend}</small>}
     </article>;
    })}
   </div>
   <div className="operational-health-counters">
    {counters.map(item=><div key={item.key} data-testid={'operational-health-counter-'+item.key}>
     <strong>{el?item.el:item.en}</strong><span>{status.counters?.[item.key]??'—'}</span>
    </div>)}
   </div>
   <details open={!compact}><summary>{label('Background processing queues','Ουρές εργασιών')} · {QUEUES.filter(q=>status.queues?.[q.key]?.status==='attention').length} {label('need attention','χρειάζονται προσοχή')}</summary>
   <div className="table-wrap"><table><thead><tr><th>{label('Queue','Ουρά')}</th><th>{label('Waiting / active','Σε αναμονή / ενεργά')}</th><th>{label('Oldest job','Παλαιότερη εργασία')}</th></tr></thead>
    <tbody>{QUEUES.map(q=><tr key={q.key} data-testid={'operational-health-queue-'+q.key}>
     <td><Link to={q.path} className="text-link">{el?q.el:q.en}</Link></td>
     <td className="mono">{status.queues?.[q.key]?.count??'—'}
      {status.queues[q.key]?.status==='attention'&&<span className="operational-health-queue-attention" data-testid={'operational-health-attention-'+q.key}>{label('Needs review','Χρειάζεται έλεγχο')}</span>}
     </td>
     <td>{formatTime(status.queues?.[q.key]?.oldest_at,language)}</td>
    </tr>)}</tbody></table></div></details>
   <p className="operational-health-updated">
    {label('Last checked','Τελευταίος έλεγχος')}: {formatTime(status.generated_at,language)} · {label('Updates every 30 seconds while this tab is visible. A configured provider does not guarantee successful delivery.',
      'Ανανέωση κάθε 30 δευτερόλεπτα όσο η καρτέλα είναι ορατή. Η ρύθμιση παρόχου δεν εγγυάται επιτυχημένη παράδοση.')}
   </p>
  </>}
 </section>;
}
