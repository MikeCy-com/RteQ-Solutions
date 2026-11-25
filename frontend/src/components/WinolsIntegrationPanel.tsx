import React,{useEffect,useRef,useState} from 'react';
import {RefreshCw,Search,ShieldCheck,PlugZap} from 'lucide-react';
import {api} from '../api';
import {Button,Badge,Empty} from './Elements';

type Props={language:string;canManage:boolean;onError:(error:any)=>void;
 orderId?:string;items?:any[];assets?:any[]};

export default function WinolsIntegrationPanel({language,canManage,onError,orderId,items=[],assets=[]}:Props){
 const greek=language==='el';
 const onErrorRef=useRef(onError);
 useEffect(()=>{onErrorRef.current=onError;},[onError]);
 const[status,setStatus]=useState<any|null>(null);
 const[jobs,setJobs]=useState<any[]>([]);
 const[loading,setLoading]=useState(true);
 const[busy,setBusy]=useState('');
 const[verification,setVerification]=useState<{jobId:string;ref:string}|null>(null);
 const[checks,setChecks]=useState<Record<string,boolean>>({});
 const[technicalNote,setTechnicalNote]=useState('');
 const checkKeys=['hardware_verified','software_verified','flash_layout_verified','checksum_verified','rights_verified','fitment_verified'];
 const checkLabels:any={hardware_verified:greek?'HW ταυτοποιήθηκε':'Hardware ID verified',
  software_verified:greek?'SW ταυτοποιήθηκε':'Software ID verified',
  flash_layout_verified:greek?'Διάταξη αρχείου συμβατή':'Flash layout compatible',
  checksum_verified:greek?'Checksum επιβεβαιώθηκε':'Checksum independently verified',
  rights_verified:greek?'Δικαιώματα χρήσης επιβεβαιώθηκαν':'Usage rights confirmed',
  fitment_verified:greek?'Συμβατότητα επιβεβαιώθηκε':'Vehicle and ECU fitment verified'};

 const refresh=async()=>{setLoading(true);try{
   const [configuration,results]=await Promise.all([
    api('/winols/status'),
    api(orderId?'/winols/orders/'+encodeURIComponent(orderId)+'/matches':'/winols/jobs')
   ]);
   setStatus(configuration);setJobs(Array.isArray(results)?results:[]);
  }catch(error){onError(error);}finally{setLoading(false);}
 };
 useEffect(()=>{let cancelled=false;
   Promise.all([api('/winols/status'),api(orderId?'/winols/orders/'+encodeURIComponent(orderId)+'/matches':'/winols/jobs')])
    .then(([configuration,results])=>{if(!cancelled){setStatus(configuration);setJobs(Array.isArray(results)?results:[]);}})
    .catch(error=>{if(!cancelled)onErrorRef.current(error);})
    .finally(()=>{if(!cancelled)setLoading(false);});
   return()=>{cancelled=true;};
 },[orderId]);
 const originals=assets.filter(a=>a.role==='input'&&a.status==='clean'&&!a.is_deleted&&(a.category||'original')==='original').sort((a,b)=>(b.created_at||'').localeCompare(a.created_at||''));
 const cleanOriginal=originals.length>0;const originalHash=originals[0]?.sha256||'';
 const canQueue=!!status?.enabled&&canManage&&cleanOriginal;
 const queue=async(itemId:string)=>{setBusy(itemId);try{
   await api('/winols/orders/'+encodeURIComponent(orderId||'')+'/items/'+encodeURIComponent(itemId)+'/search','POST');
   await refresh();
  }catch(error){onError(error);}finally{setBusy('');}
 };
 const verify=async()=>{if(!verification||technicalNote.trim().length<20||!checkKeys.every(key=>checks[key]))return;
  setBusy(verification.jobId);
  try{
   await api('/winols/jobs/'+encodeURIComponent(verification.jobId)+'/verify-match','POST',{
    source_ref:verification.ref,technical_note:technicalNote.trim(),
    ...Object.fromEntries(checkKeys.map(key=>[key,!!checks[key]]))
   });
   setVerification(null);setChecks({});setTechnicalNote('');
   await refresh();
  }catch(error){onError(error);}finally{setBusy('');}
 };
 const existing=(itemId:string)=>jobs.find(j=>j.item_id===itemId&&j.original_sha256===originalHash);
 const retry=async(jobId:string)=>{setBusy(jobId);try{
   await api('/winols/jobs/'+encodeURIComponent(jobId)+'/retry','POST');
   await refresh();
  }catch(error){onError(error);}finally{setBusy('');}};

 return <section className="winols-integration" data-testid="winols-integration-panel">
  <header className="file-section-heading"><div>
   <h2><PlugZap size={19} aria-hidden="true"/> {greek?'Σύνδεση WinOLS':'WinOLS integration'}</h2>
   <p>{greek?'Εργασίες αναζήτησης για αδειοδοτημένο WinOLS με OLS530 Lua. Τα αποτελέσματα χρειάζονται ανθρώπινη επαλήθευση.':'Search jobs for a licensed WinOLS OLS530 Lua installation. Results must be verified by staff.'}</p>
   </div><Button variant="secondary small" disabled={loading} onClick={refresh}><RefreshCw size={15}/>{greek?'Ανανέωση':'Refresh'}</Button></header>
  <div className="winols-connection-state" role="status">
   <ShieldCheck size={19} aria-hidden="true"/>
   <div><strong>{loading?(greek?'Έλεγχος κατάστασης':'Checking connection'):status?.enabled?(status.agent_polling?(greek?'Ο τοπικός πράκτορας επικοινωνεί':'Agent recently polled'):(greek?'Ρυθμισμένο, αλλά ο πράκτορας είναι εκτός σύνδεσης':'Configured, but agent has not polled recently')):(greek?'Δεν έχει ενεργοποιηθεί':'Integration not enabled')}</strong>
    <small>{greek?'Προεπιλογή: μόνο προτεινόμενα αποτελέσματα, χωρίς αυτόματη παράδοση αρχείων.':'Default: match suggestions only. Automatic file delivery is disabled.'}</small>
   </div>
  </div>
  {orderId&&<div className="winols-action-panel">
   <h3>{greek?'Αναζήτηση παρόμοιου αρχείου':'Find a matching calibration project'}</h3>
   {!cleanOriginal&&<p>{greek?'Πρώτα ανεβάστε ένα γνήσιο αρχείο και ολοκληρώστε τον έλεγχο ασφάλειας.':'First upload an original and wait for a clean malware scan.'}</p>}
   {items.map(item=><div key={item.id} className="winols-action-item">
    <div><strong>{item.name?.[language]||item.name?.en||item.service_id}</strong><small>{greek?'Κατάσταση':'Item status'}: {item.state}</small></div>
    {canManage&&<Button variant="secondary small" data-testid={`winols-search-${item.id}`}
      disabled={!canQueue||!!busy||!!existing(item.id)||!['draft','working','revision_requested'].includes(item.state)||item.fitment?.state!=='confirmed'}
      onClick={()=>queue(item.id)}><Search size={15}/>{busy===item.id?(greek?'Αναζήτηση...':'Queuing...'):(greek?'Αναζήτηση WinOLS':'Request match')}</Button>}
   </div>)}
  </div>}
  <h3>{greek?'Εργασίες αναζήτησης':'Search jobs'}</h3>
  {jobs.length?<div className="table-wrap"><table className="file-price-table">
   <thead><tr><th>{greek?'Εργασία':'Job'}</th><th>{greek?'Κατάσταση':'Status'}</th><th>{greek?'Πιθανά αποτελέσματα':'Candidate results'}</th></tr></thead>
   <tbody>{jobs.map(job=><tr key={job.id}><td className="mono">{job.id.slice(0,12)}{!orderId&&<small>{job.order_id}</small>}</td><td><Badge value={job.status}/></td><td>
    {job.candidates?.length?job.candidates.map((candidate:any)=><div key={candidate.source_ref} className="winols-candidate">
     <strong>{candidate.source_ref}</strong> · {candidate.similarity_percent}% 
     <small>{greek?'Μη επαληθευμένη πρόταση· απαιτείται ανθρώπινος έλεγχος HW/SW, checksum και δικαιωμάτων χρήσης.':'Unverified suggestion: staff must confirm HW/SW, checksum and usage rights.'}</small>
     {job.match_verified&&job.verified_candidate_ref===candidate.source_ref?<small><strong>{greek?'Επαληθεύτηκε από προσωπικό · όχι έγκριση παράδοσης':'Staff verified · not cleared for delivery'}</strong></small>:
      canManage&&orderId&&job.status==='review_required'&&!job.match_verified&&
       <Button variant="secondary small" data-testid={`verify-match-${job.id}`} onClick={()=>{setVerification({jobId:job.id,ref:candidate.source_ref});setChecks({});setTechnicalNote('');}}>
        {greek?'Επιβεβαίωση συμβατότητας':'Verify compatibility'}</Button>}
    </div>):(job.message||'—')}
    {canManage&&['failed','no_match'].includes(job.status)&&<div className="file-row-actions"><Button variant="secondary small" data-testid={`winols-retry-${job.id}`} disabled={!!busy||!status?.enabled} onClick={()=>retry(job.id)}>{greek?'Νέα προσπάθεια':'Retry search'}</Button></div>}
   </td></tr>)}</tbody></table></div>:!loading&&<Empty title={greek?'Δεν υπάρχουν αναζητήσεις':'No WinOLS searches yet'}/>}
  {verification&&<div className="winols-verification" data-testid="winols-verification-checklist">
   <h3>{greek?'Ανεξάρτητη επιβεβαίωση συμβατότητας':'Independent compatibility confirmation'}</h3>
   <p>{greek?'Απαιτείται τεχνικός έλεγχος. Η επαλήθευση επιτρέπει μόνο υπολογισμό χρόνου παράδοσης από ιστορικά δεδομένα. Δεν εγκρίνει ή αποστέλλει αρχείο.':'All checks must be independently completed. Verification can inform delivery estimates only; it does not approve or send any file.'}</p>
   {checkKeys.map(key=><label key={key} className="winols-verification-check">
    <input type="checkbox" checked={!!checks[key]} onChange={e=>setChecks(c=>({...c,[key]:e.target.checked}))}/>{checkLabels[key]}
   </label>)}
   <label>{greek?'Τεκμηρίωση ελέγχου (τουλάχιστον 20 χαρακτήρες)':'Technical review evidence (at least 20 characters)'}
    <textarea rows={3} maxLength={1500} value={technicalNote} onChange={e=>setTechnicalNote(e.target.value)}/>
   </label>
   <div className="file-row-actions">
    <Button variant="secondary small" onClick={()=>setVerification(null)}>{greek?'Άκυρο':'Cancel'}</Button>
    <Button disabled={!!busy||technicalNote.trim().length<20||!checkKeys.every(key=>checks[key])}
      onClick={verify}>{greek?'Καταχώρηση επαλήθευσης':'Record verification'}</Button>
   </div>
  </div>}
 </section>;
}
