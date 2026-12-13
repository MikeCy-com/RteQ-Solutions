import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {ArrowUpRight,RefreshCw} from 'lucide-react';
import {api} from '../api';
import QualityReport from './QualityReport';
import OperationalHealth from './OperationalHealth';
import './editor-tools.css';

const queues=[
 ['registrations','Registrations','Εγγραφές','/workspace/registrations'],
 ['site','Website approval','Έγκριση ιστότοπου','/workspace/cms'],
 ['entries','Content in review','Περιεχόμενο σε έλεγχο','/workspace/cms?tab=review_queue'],
 ['products','Product drafts','Πρόχειρα προϊόντων','/workspace/shop/products?status=draft'],
];

export default function SuperAdminOverview({el}:{el:boolean}){
 const [report,setReport]=useState<any>(null);
 const [failed,setFailed]=useState(false);
 const [tick,refresh]=useState(0);
 useEffect(()=>{
  let active=true,busy=false;
  async function load(){
   if(busy||document.visibilityState==='hidden')return;
   busy=true;
   try{
    const next=await api('/admin/editor-overview');
    if(!next?.counts)throw new Error();
    if(active){setReport(next);setFailed(false);}
   }catch{if(active)setFailed(true);}
   finally{busy=false;}
  }
  void load();
  const id=window.setInterval(load,60000);
  document.addEventListener('visibilitychange',load);
  return ()=>{active=false;window.clearInterval(id);document.removeEventListener('visibilitychange',load);};
 },[tick]);
 return <section className="editor-overview" data-testid="super-admin-overview">
  <header><div><span className="eyebrow">Super Admin</span>
   <h2>{el?'Εγκρίσεις και πρόχειρα':'Approvals and drafts'}</h2></div>
   <button className="btn small secondary" type="button" onClick={()=>refresh(t=>t+1)}><RefreshCw size={15}/>{el?'Ανανέωση':'Refresh'}</button>
  </header>
  {failed&&<p role="alert">{el?'Αποτυχία ανανέωσης. Οι αριθμοί μπορεί να είναι παλιοί.':'Refresh failed. Previous counts may be out of date.'}</p>}
  {!report&&!failed&&<p role="status">{el?'Φόρτωση…':'Checking queues…'}</p>}
  {report&&<><nav className="editor-queues" aria-label={el?'Εγκρίσεις':'Approval queues'}>
   {queues.filter(([key])=>key in report.counts).map(([key,en,gr,path])=>
    <Link key={key} to={path}><span>{el?gr:en}<ArrowUpRight size={16}/></span>
     <strong>{report.counts[key]??(el?'Μη διαθέσιμο':'Unavailable')}</strong>
    </Link>)}
  </nav><small>{el?'Έλεγχος':'Checked'} · {new Date(report.checked).toLocaleTimeString(el?'el-GR':'en-GB')}</small></>}
  <QualityReport el={el}/>
  <StorageReadiness el={el}/>
  <OperationalHealth compact/>
  <Link className="text-link" to="/workspace/settings?tab=operations_alerts">{el?'Διαχείριση ειδοποιήσεων':'Review operational alerts'} ↗</Link>
 </section>;
}

export function StorageReadiness({el}:{el:boolean}){
 const [report,setReport]=useState<any>(null);
 const [busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 const t=(en:string,gr:string)=>el?gr:en;
 async function check(){
  if(busy)return;
  setBusy(true);setFailed(false);setReport(null);
  try{
   const next=await api('/admin/storage-readiness');
   if(!next?.checks)throw new Error();
   setReport(next);
  }catch{setFailed(true);}finally{setBusy(false);}
 }
 const status:Record<string,string>={
  ready:t('Checks passed','Επιτυχής έλεγχος'),
  access:t('Review database permissions','Ελέγξτε τα δικαιώματα βάσης'),
  restart:t('Access changed. Repeat startup during maintenance.','Επαναλάβετε την εκκίνηση κατά τη συντήρηση.'),
  indexes:t('Check database indexes before rollout','Ελέγξτε τα ευρετήρια πριν τη διάθεση'),
  unknown:t('Could not verify','Δεν ήταν δυνατή η επαλήθευση'),
 };
 return <section className="storage-readiness" aria-busy={busy}>
  <header><h3>{t('Storage readiness','Ετοιμότητα αποθήκευσης')}</h3>
   <button className="btn small secondary" data-testid="check-storage" type="button" disabled={busy} onClick={check}>
    {busy?t('Checking…','Έλεγχος…'):t('Run checks','Εκτέλεση ελέγχων')}
   </button>
  </header>
  {failed&&<p role="alert">{t('Storage could not be verified. Check your session and retry.','Αποτυχία ελέγχου. Ελέγξτε τη σύνδεσή σας και δοκιμάστε ξανά.')}</p>}
  {report&&<div role="status">
   <small>{report.restricted?t('Restricted database access and indexes','Περιορισμένη πρόσβαση και ευρετήρια'):t('Index checks only','Έλεγχος ευρετηρίων μόνο')} · {new Date(report.checked).toLocaleTimeString(el?'el-GR':'en-GB')}</small>
   <dl>{[['shop_saved_carts',t('Saved carts','Αποθηκευμένα καλάθια')],['workshop_jobs',t('Workshop jobs','Εργασίες συνεργείου')],['editor_recovery',t('Draft recovery','Ανάκτηση πρόχειρων')]].map(([key,title])=>
    <div key={key}><dt>{title}</dt><dd data-ready={report.checks[key]==='ready'}>{status[report.checks[key]]||status.unknown}</dd></div>)}</dl>
  </div>}
 </section>;
}
