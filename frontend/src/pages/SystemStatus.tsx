import React,{useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {ChevronRight,RefreshCw,ShieldCheck,CheckCircle2,AlertTriangle,Clock,CalendarDays} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Level,LevelIcon,levelLabel,levels,Snapshot,useSystem} from '../components/SystemIndicator';
import {labels} from '../components/statusLabels';
import OperationalHealth from '../components/OperationalHealth';
import HelpHint from '../components/HelpHint';
import {businessHint} from '../business-hints';
import '../system-status.css';

const utcDay=(offset=0)=>new Date(Date.now()+offset*86400000).toISOString().slice(0,10);
const clock=(stamp:string)=>new Date(stamp).toISOString().slice(11,19);
const Pill=({level,el}:{level:Level;el:boolean})=><span className={'ss-pill is-'+level}><LevelIcon level={level} size={15}/>{levelLabel(level,el)}</span>;

function Security({data,el}:{data:Snapshot;el:boolean}){
 const {user}=useApp(),{L}=labels(el);
 const base=useLocation().pathname.startsWith('/portal')?'/portal/profile':'/workspace/profile';
 const checks=data.security;
 const tips=[
  [checks.email,L('Email verified','Επαληθευμένο email'),L('Verify your email address','Επαληθεύστε το email σας')],
  [checks.mfa,L('Two-step verification enabled','Ενεργή επαλήθευση δύο βημάτων'),L('Enable two-step verification','Ενεργοποιήστε την επαλήθευση δύο βημάτων')],
  ...(checks.mfa?[[checks.recovery,L('Recovery codes available','Διαθέσιμοι κωδικοί ανάκτησης'),L('Generate new recovery codes','Δημιουργήστε κωδικούς ανάκτησης')]]:[])
 ];
 const has=(p:string)=>user.permissions?.includes(p);
 const advice:string[]=[];
 if(data.operations)advice.push(L('Review privileged accounts and remove access that staff no longer need.','Ελέγξτε τους προνομιούχους λογαριασμούς και αφαιρέστε περιττή πρόσβαση.'));
 if(has('finance.read')||has('pos.sell'))advice.push(L('Verify payment changes with a known contact before approving them.','Επαληθεύστε αλλαγές πληρωμών με γνωστή επαφή πριν τις εγκρίνετε.'));
 if(has('remote.start')||has('support.write'))advice.push(L('Confirm the device and customer consent before remote access.','Επιβεβαιώστε τη συσκευή και τη συγκατάθεση πριν την απομακρυσμένη πρόσβαση.'));
 if(has('marketing.write')||has('cms.write'))advice.push(L('Check destinations and publishing permissions before sharing a campaign.','Ελέγξτε συνδέσμους και δικαιώματα δημοσίευσης πριν μοιραστείτε καμπάνια.'));
 if(has('sales.view')||has('dealer.read'))advice.push(L('Confirm the recipient and account before sending a quote.','Ελέγξτε παραλήπτη και λογαριασμό πριν στείλετε προσφορά.'));
 if(!advice.length)advice.push(L('Review your sessions and sign out devices you no longer use. Never share a sign-in code.','Ελέγξτε τις συνεδρίες και αποσυνδέστε παλιές συσκευές. Μη μοιράζεστε κωδικούς σύνδεσης.'));
 return <aside className="ss-panel ss-security" data-testid="account-security-checks">
  <h2><ShieldCheck size={19}/>{L('Your security','Ασφάλεια λογαριασμού')}</h2>
  {tips.map(([ok,yes,no])=><Link key={String(yes)} to={base+'?tab=sign_in_security'}>{ok?<CheckCircle2 size={17}/>:<AlertTriangle size={17}/>}<span>{ok?yes:no}</span><ChevronRight size={14}/></Link>)}
  <Link to={base+'?tab=active_sessions'}><Clock size={17}/><span>{L('Review active sessions','Ενεργές συνεδρίες')}</span><ChevronRight size={14}/></Link>
  <h3>{L('Recommended for you','Προτάσεις για εσάς')}</h3>
  {advice.map(tip=><p key={tip}>{tip}</p>)}
 </aside>;
}

function Current({data,el}:{data:Snapshot;el:boolean}){
 const {L,services,explain}=labels(el);
 const [issuesOnly,setIssuesOnly]=useState(false);
 const rows=Object.entries(data.services).sort(([a,x],[b,y])=>levels.indexOf(y.state)-levels.indexOf(x.state)||services[a]?.localeCompare(services[b])||0);
 const visible=rows.filter(([,v])=>!issuesOnly||v.state!=='operational');
 return <>
  <div className="ss-grid">
   <section className="ss-panel">
    <div className="ss-row"><h2>{L('Services','Υπηρεσίες')}<HelpHint title={L('Services','Υπηρεσίες')} content={businessHint('service_status',el?'el':'en')}/></h2>
     <label><input type="checkbox" checked={issuesOnly} onChange={e=>setIssuesOnly(e.target.checked)}/>{L('Issues only','Μόνο προβλήματα')}</label>
    </div>
    <div className="ss-columns ss-caption"><span>{L('Service','Υπηρεσία')}</span><span>{L('Check time','Διάρκεια')}</span><span>{L('Status','Κατάσταση')}</span></div>
    {visible.map(([key,item])=><details key={key} className={'ss-service is-'+item.state} data-testid={'status-'+key} open={item.state!=='operational'&&!data.stale}>
     <summary className="ss-columns"><span><ChevronRight size={15}/>{services[key]||key}</span>
      <span className="ss-time">{item.ms==null?'—':item.ms+' ms'}</span><Pill level={item.state} el={el}/></summary>
     <p>{explain(key,item.reason)}</p>
    </details>)}
    {!visible.length&&<p>{L('No issues in the latest checks.','Δεν υπάρχουν προβλήματα στους τελευταίους ελέγχους.')}</p>}
    <p className="ss-note">{L('Times measure individual checks. A dash means timing is unavailable. These checks do not complete purchases or send messages.','Οι χρόνοι αφορούν επιμέρους ελέγχους. Η παύλα δηλώνει ότι δεν υπάρχει χρονομέτρηση. Δεν γίνονται αγορές ή αποστολές μηνυμάτων.')}</p>
   </section>
   <Security el={el} data={data}/>
  </div>
  {data.operations&&<OperationalHealth/>}
 </>;
}

type Incident={key:string;state:Level;reason:string;from:string;last:string;until:string|null;resolved:boolean};
type Report={day:string;samples:number;operational:number;first:string;last:string;incidents:Incident[];gaps:{from:string;to:string}[]};

function History({el,version}:{el:boolean;version:number}){
 const {L,services,explain}=labels(el);
 const [day,pick]=useState(utcDay()),[retry,reload]=useState(0),[report,setReport]=useState<Report>(),[failed,fail]=useState(false);
 useResourceEffect(()=>{
  let active=true;const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),15000);
  setReport(undefined);fail(false);
  api<Report>('/system-status/history?day='+day,'GET',undefined,{},controller.signal).then(result=>{
   if(result?.day!==day)throw Error('Missing history');
   if(active)setReport(result);
  }).catch(()=>{if(active)fail(true);}).finally(()=>clearTimeout(timer));
  return()=>{active=false;controller.abort();clearTimeout(timer);};
 },[day,retry,version]);
 const rows=report?.day===day?report:undefined;
 return <section className="ss-panel" data-testid="status-history">
  <div className="ss-row">
   <h2><CalendarDays size={20}/>{L('Daily history','Ημερήσιο ιστορικό')}<HelpHint title={L('Daily history','Ημερήσιο ιστορικό')} content={businessHint('status_history',el?'el':'en')}/></h2>
   <label>{L('Date','Ημερομηνία')} · UTC
    <input data-testid="history-day" type="date" min={utcDay(-29)} max={utcDay()} value={day} onChange={e=>{if(e.target.value&&e.target.validity.valid)pick(e.target.value);}}/>
   </label>
  </div>
  <p>{L('Last 30 days. Times reflect observed checks, in UTC.','Τελευταίες 30 ημέρες. Ώρες καταγραφής σε UTC.')}</p>
  {failed?<button className="btn secondary" onClick={()=>reload(v=>v+1)}>{L('Retry history','Επανάληψη')}</button>:
   !rows?<p role="status">{L('Loading history…','Φόρτωση ιστορικού…')}</p>:
   !rows.samples?<p>{L('No checks were recorded for this date.','Δεν καταγράφηκαν έλεγχοι για αυτή την ημερομηνία.')}</p>:<>
    <div className="ss-coverage"><strong>{clock(rows.first)} – {clock(rows.last)}</strong>
     <span>{rows.operational} / {rows.samples} {L('checks fully operational','έλεγχοι χωρίς πρόβλημα')}</span>
     <span>{rows.incidents.length} {L('incidents','συμβάντα')}</span>
    </div>
    {rows.gaps.map(gap=><p key={gap.from} className="ss-gap">{L('Monitoring gap','Κενό καταγραφής')} · {clock(gap.from)} – {clock(gap.to)}</p>)}
    {!rows.incidents.length&&<p>{L('No issues observed during recorded checks.','Δεν εντοπίστηκαν προβλήματα στους καταγεγραμμένους ελέγχους.')}</p>}
    {rows.incidents.map(i=><article key={i.key+i.from} className={'ss-incident is-'+i.state}>
     <div className="ss-row"><h3>{services[i.key]}</h3><Pill level={i.state} el={el}/></div>
     <p>{explain(i.key,i.reason)}</p>
     <small>{L('First seen','Πρώτη καταγραφή')} {clock(i.from)} · {i.resolved?L('Recovered','Αποκατάσταση'):i.until?L('Status changed','Αλλαγή κατάστασης'):L('Last observed','Τελευταία καταγραφή')} {clock(i.until||i.last)}</small>
    </article>)}
   </>}
 </section>;
}

export default function SystemStatus(){
 const {language}=useApp(),el=language==='el',{L}=labels(el);
 const {data,level,refresh,loading,error,slow}=useSystem();
 const [history,show]=useState(false),[version,bump]=useState(0);
 const headline=error?L('Cannot reach system status','Αδυναμία σύνδεσης'):!data?L('Checking services…','Έλεγχος υπηρεσιών…'):
  data.stale?L('Waiting for a fresh reading','Αναμονή νέας μέτρησης'):level==='operational'?L('All monitored services are operational','Όλες οι ελεγχόμενες υπηρεσίες λειτουργούν'):
  slow&&data.state==='operational'?L('The connection to the portal is slow','Η σύνδεση με την πύλη είναι αργή'):
  level==='warning'?L('Some services need attention','Ορισμένες υπηρεσίες χρειάζονται προσοχή'):L('Some services are unavailable','Ορισμένες υπηρεσίες δεν είναι διαθέσιμες');
 return <div className="ss-page" data-testid="system-status">
  <div className="ss-row">
   <h1>{L('System status','Κατάσταση συστήματος')}</h1>
   <button className="btn secondary small" disabled={loading} onClick={()=>{refresh();bump(v=>v+1);}}><RefreshCw size={15}/>{L('Refresh','Ανανέωση')}</button>
  </div>
  <div className="ss-tabs">
   <button aria-pressed={!history} onClick={()=>show(false)}>{L('Current status','Τρέχουσα κατάσταση')}</button>
   <button data-testid="open-history" aria-pressed={history} onClick={()=>show(true)}>{L('History & incidents','Ιστορικό και συμβάντα')}</button>
  </div>
  {history?<History el={el} version={version}/>:<>
   <section className={'ss-summary is-'+level} role="status" data-testid="status-summary">
    <LevelIcon level={level} size={27}/>
    <div><h2>{headline}</h2><p>{error?L('Check your connection and retry. The state of other services is unknown.','Ελέγξτε τη σύνδεσή σας και δοκιμάστε ξανά. Η κατάσταση των υπηρεσιών είναι άγνωστη.'):
      data?.at?L('Last checked','Τελευταίος έλεγχος')+' · '+new Date(data.at).toLocaleString(el?'el-GR':'en-GB'):L('No readings yet','Δεν υπάρχουν μετρήσεις')}</p></div>
    {data&&!data.stale&&<div className="ss-counts">{levels.map(l=><span key={l}><b>{Object.values(data.services).filter(i=>i.state===l).length}</b>{levelLabel(l,el)}</span>)}</div>}
   </section>
   {data&&<Current data={data} el={el}/>}
  </>}
 </div>;
}
