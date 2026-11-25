import React,{useEffect,useRef,useState} from 'react';
import {AlertTriangle,CheckCircle2,ClipboardCheck,RefreshCcw} from 'lucide-react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {Button} from './Elements';

type Alert={id:string;order_id:string;order_no:string;status:string;
 action_status:string;assigned_user_id?:string;action_title:string;next_action:string};
type Props={language:string;onError:(error:any)=>void;orderId?:string};
export default function WinolsActionAlerts({language,onError,orderId}:Props){
 const greek=language==='el';
 const onErrorRef=useRef(onError);
 useEffect(()=>{onErrorRef.current=onError;},[onError]);
 const[alerts,setAlerts]=useState<Alert[]>([]);
 const[loaded,setLoaded]=useState(false);
 const[unavailable,setUnavailable]=useState(false);
 const[busy,setBusy]=useState('');
 const[notes,setNotes]=useState<Record<string,string>>({});
 const refresh=async()=>{try{
  const rows=await api('/winols/alerts');
  setAlerts(Array.isArray(rows)?rows:[]);
  setLoaded(true);setUnavailable(false);
 }catch(error){setLoaded(true);setUnavailable(true);onError(error);}};
 useEffect(()=>{let live=true;
  const load=()=>api('/winols/alerts').then(rows=>{if(live){setAlerts(Array.isArray(rows)?rows:[]);setLoaded(true);setUnavailable(false);}})
      .catch(error=>{if(live){setLoaded(true);setUnavailable(true);onErrorRef.current(error);}});
  void load();
  const handle=window.setInterval(()=>{if(document.visibilityState==='visible')void load();},45000);
  return()=>{live=false;window.clearInterval(handle);};
 },[orderId]);
 const visible=orderId?alerts.filter(a=>a.order_id===orderId):alerts;
 const update=async(alert:Alert,action:'acknowledge'|'resolve')=>{
  const reason=(notes[alert.id]||'').trim();
  if(reason.length<10)return;
  setBusy(alert.id);
  try{
   await api('/winols/alerts/'+encodeURIComponent(alert.id)+'/action','POST',{action,reason});
   await refresh();
   setNotes(current=>({...current,[alert.id]:''}));
  }catch(error){onError(error);}finally{setBusy('');}
 };
 if(!visible.length&&!unavailable)return null;
 if(unavailable)return <section className="winols-action-alerts" role="alert" data-testid="winols-alerts-unavailable"><header><AlertTriangle size={22}/><div><h2>{greek?'Ο έλεγχος ειδοποιήσεων δεν είναι διαθέσιμος':'File action alerts cannot be checked'}</h2><p>{greek?'Η κατάσταση των εργασιών δεν επιβεβαιώθηκε. Ελέγξτε ξανά πριν θεωρήσετε ότι δεν υπάρχουν εκκρεμότητες.':'Alert status is unverified. Please retry before assuming there are no pending manual actions.'}</p></div><Button variant="secondary small" onClick={refresh}><RefreshCcw size={15}/>{greek?'Ξανά':'Retry'}</Button></header></section>;
 return <section className="winols-action-alerts" role="region" aria-label={greek?'Αναγκαία ενέργεια αρχείων':'File action required'} data-testid="winols-action-alerts">
  <header><AlertTriangle size={22} aria-hidden="true"/><div><h2>{greek?'Απαιτείται ενέργεια από τεχνικό ή διαχειριστή':'Technician or admin action required'}</h2>
   <p>{greek?`Υπάρχουν ${visible.length} αναζητήσεις χωρίς αποτέλεσμα ή με σφάλμα. Η παραγγελία παραμένει σε επεξεργασία.`:
    `${visible.length} search(es) need manual review. Customer processing continues normally.`}</p></div>
   <Button variant="secondary small" onClick={refresh}><RefreshCcw size={15}/>{greek?'Ανανέωση':'Refresh'}</Button>
  </header>
  <div className="winols-alert-list">{visible.map(alert=><article className="winols-alert-item" key={alert.id} data-testid={`winols-alert-${alert.id}`}>
   <div className="winols-alert-title"><strong>{alert.status==='no_match'?(greek?'Δεν βρέθηκε αντίστοιχο αρχείο':'No matching file found'):
    (greek?'Η αναζήτηση απέτυχε':'Search failed')}</strong>
    <span>{alert.action_status==='in_progress'?(greek?'Σε χειρισμό':'Being handled'):(greek?'Ανοικτή ειδοποίηση':'Open action')}</span></div>
   <p>{greek?'Ελέγξτε το αρχικό αρχείο και αναλάβετε χειροκίνητη επεξεργασία ή εγκεκριμένη εναλλακτική.':'Check the original and continue manually or with an approved alternative. Do not deliver unverified matches.'}</p>
   <Link className="text-link" to={`/workspace/files/${alert.order_id}`}>{greek?'Άνοιγμα παραγγελίας':'Open order'} {alert.order_no}</Link>
   <label>{greek?'Εσωτερική σημείωση ενέργειας':'Internal action note'}
    <textarea maxLength={1000} minLength={10} rows={2} value={notes[alert.id]||''}
      onChange={event=>setNotes(current=>({...current,[alert.id]:event.target.value}))}
      placeholder={greek?'Ελάχιστο 10 χαρακτήρες':'Describe the next action (min. 10 characters)'}/></label>
   <div className="winols-alert-actions">
    {alert.action_status!=='in_progress'&&<Button variant="secondary small" disabled={busy===alert.id||(notes[alert.id]||'').trim().length<10}
      onClick={()=>update(alert,'acknowledge')}><ClipboardCheck size={15}/>{greek?'Ανάληψη ελέγχου':'Acknowledge & investigate'}</Button>}
    <Button variant="secondary small" disabled={busy===alert.id||(notes[alert.id]||'').trim().length<10}
      onClick={()=>update(alert,'resolve')}><CheckCircle2 size={15}/>{greek?'Ολοκληρώθηκε ο χειρισμός':'Mark action resolved'}</Button>
   </div>
  </article>)}</div>
 </section>;
}
