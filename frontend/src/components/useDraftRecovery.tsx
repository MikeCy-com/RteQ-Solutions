import React,{useEffect,useRef,useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Difference} from './RevisionCompare';

type Copy={base:number;tag:string;saved:string;data:any};
type Session={path:string;tag?:string;closed:boolean;active:boolean;queue:Promise<void>;last?:string;paused:boolean};
const empty=()=>Promise.resolve();
export function useDraftRecovery(area:string,target:string,base:number,data:any,dirty:boolean,restore:(value:any)=>void){
 const {language,user}=useApp();
 const el=language==='el';
 const path=target&&user?.id?'/editor/recovery/'+area+'/'+encodeURIComponent(target):'';
 const [candidate,setCandidate]=useState<Copy|null>(null);
 const [mode,setMode]=useState('loading');
 const [stamp,setStamp]=useState('');
 const [attempt,retry]=useState(0);
 const ref=useRef<Session|null>(null);
 const timer=useRef<number|undefined>(undefined);
 const encoded=dirty&&data?JSON.stringify(data):'';
 useEffect(()=>{
  const session:Session={path,closed:false,active:true,queue:empty(),paused:true};
  ref.current=session;
  setCandidate(null);setMode('loading');setStamp('');
  if(path)api(path).then(row=>{
   if(!session.active||session.closed)return;
   if(row?.tag&&row.data){
    session.tag=row.tag;setCandidate(row);setMode('found');
   }else{session.paused=false;setMode('ready');}
  }).catch(()=>{if(session.active&&!session.closed)setMode('error');});
  return ()=>{session.active=false;window.clearTimeout(timer.current);};
 },[path,user?.id,attempt]);
 const writable=['ready','pending','writing','saved'].includes(mode);
 useEffect(()=>{
  const session=ref.current;
  if(!writable||!path||!encoded||!session||session.closed||session.paused)return;
  setMode('pending');
  timer.current=window.setTimeout(()=>{
   session.queue=session.queue.then(async()=>{
    if(session.closed||session.paused||!session.active)return;
    if(session.last===encoded){setMode('saved');return;}
    setMode('writing');
    try{
     const saved=await api(session.path,'PUT',{base,previous:session.tag||null,data:JSON.parse(encoded)});
     session.tag=saved.tag;session.last=encoded;
     if(session.active&&!session.closed){setStamp(saved.saved);setMode('saved');}
    }catch(error:any){
     session.paused=true;
     if(session.active&&!session.closed)setMode(error?.status===409||error?.code==='RECOVERY_CHANGED'?'conflict':'error');
    }
   });
  },1200);
  return ()=>window.clearTimeout(timer.current);
 },[path,writable,encoded,base,attempt]);
 // The editor calls this only after the real save succeeds. Serialize cleanup
 // behind an in-flight recovery write and never delete another tab's tag.
 const clear=()=>{
  const session=ref.current;
  if(!session||!session.path)return;
  window.clearTimeout(timer.current);
  session.closed=true;
  const keepUnread=session.paused;
  session.queue=session.queue.then(async()=>{
   if(session.tag&&!keepUnread)await api(session.path+'?tag='+encodeURIComponent(session.tag),'DELETE');
  }).then(()=>{if(session.active)retry(n=>n+1);}).catch(()=>{if(session.active)setMode('error');});
 };
 const discard=async()=>{
  const session=ref.current;
  if(!session||!candidate)return;
  setMode('discarding');
  try{
   await api(session.path+'?tag='+encodeURIComponent(candidate.tag),'DELETE');
   if(session.active)retry(n=>n+1);
  }catch{if(session.active){setCandidate(null);setMode('error');}}
 };
 const notice=()=>{
  if(!path||!data)return null;
  if(candidate){
   const stale=candidate.base!==base;
   return <aside className="editor-recovery" data-testid="recovery-found">
    <strong>{el?'Βρέθηκε αντίγραφο ανάκτησης':'Recovery copy available'} · {new Date(candidate.saved).toLocaleString(el?'el-GR':'en-GB')}</strong>
    <p>{stale?(el?'Η αποθηκευμένη έκδοση άλλαξε. Συγκρίνετε τις αλλαγές πριν τις μεταφέρετε.':'The saved revision changed. Compare and copy over any changes you still need.'):
     (el?'Η επαναφορά αντικαθιστά μόνο το περιεχόμενο στη φόρμα.':'Recover replaces the form only. Review it before saving.')}</p>
    <details><summary>{el?'Σύγκριση':'Compare current form with recovery copy'}</summary><Difference before={data} after={candidate.data}/></details>
    {!stale&&<button type="button" className="btn small" disabled={mode==='discarding'} data-testid="recover-copy" onClick={()=>{
     if(ref.current)ref.current.paused=false;
     restore(candidate.data);setCandidate(null);setMode('ready');
    }}>{el?'Επαναφορά':'Recover'}</button>}
    <button type="button" className="btn secondary small" disabled={mode==='discarding'} onClick={discard}>{el?'Διαγραφή αντιγράφου':'Discard copy'}</button>
   </aside>;
  }
  if(mode==='error'||mode==='conflict')return <aside className="editor-recovery" role="alert">
   {mode==='conflict'?(el?'Το αντίγραφο άλλαξε σε άλλη καρτέλα.':'Another tab changed the recovery copy.'):(el?'Αποτυχία αυτόματης ανάκτησης. Αποθηκεύστε χειροκίνητα.':'Automatic recovery unavailable. Save manually.')}
   <button type="button" className="btn secondary small" onClick={()=>retry(n=>n+1)}>{el?'Επανέλεγχος':'Check again'}</button>
  </aside>;
  if(!dirty)return null;
  const saved=mode==='saved'&&ref.current?.last===encoded&&stamp;
  return <small className="editor-autosave" role="status">{saved?
   (el?'Ιδιωτικό αντίγραφο για 7 ημέρες':'Private recovery copy saved for 7 days')+' · '+new Date(stamp).toLocaleTimeString(el?'el-GR':'en-GB'):
   (el?'Εκκρεμεί αυτόματη αποθήκευση…':'Saving recovery copy…')}</small>;
 };
 return {clear,notice:notice()};
}
