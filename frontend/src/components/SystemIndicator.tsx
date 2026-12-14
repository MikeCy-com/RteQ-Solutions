import React,{createContext,useContext,useState} from 'react';
import {Activity,AlertTriangle,CircleX} from 'lucide-react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {useApp} from '../context';
import {statusLevel,currentStatus} from '../system-status-state';
import './system-indicator.css';

export type Level='operational'|'warning'|'unavailable';
export type Reading={state:Level;reason:string;ms:number|null};
export type Snapshot={at:string|null;stale:boolean;state:Level;services:Record<string,Reading>;
 operations:boolean;security:{email:boolean;mfa:boolean;session:boolean;recovery:boolean}};
type State={data?:Snapshot;slow?:boolean;offline?:boolean;level:Level;error:boolean;loading:boolean;refresh:()=>void};
const Context=createContext<State>({level:'warning',loading:true,error:false,refresh:()=>{}});
export const useSystem=()=>useContext(Context);
export const levels:Level[]=['operational','warning','unavailable'];
export const levelLabel=(level:Level,el:boolean)=>({
 operational:el?'Σε λειτουργία':'Operational',warning:el?'Προειδοποίηση':'Warning',unavailable:el?'Μη διαθέσιμο':'Unavailable'
})[level];
export const LevelIcon=({level,size=17}:{level:Level;size?:number})=>{
 const Glyph=level==='operational'?Activity:level==='warning'?AlertTriangle:CircleX;
 return <Glyph size={size} aria-hidden="true"/>;
};

export function StatusProvider({children}:{children:React.ReactNode}){
 const [data,save]=useState<Snapshot>(),[error,fail]=useState(false),[loading,busy]=useState(true);
 const [revision,setRevision]=useState(0),[slow,setSlow]=useState(false),[offline,setOffline]=useState(false);
 const [clock,tick]=useState(Date.now());
 useResourceEffect(()=>{
  let alive=true,active:AbortController|undefined;
  let delayed:ReturnType<typeof setTimeout>|undefined,timeout:ReturnType<typeof setTimeout>|undefined;
  const clearRequestTimers=()=>{clearTimeout(delayed);clearTimeout(timeout);};
  const disconnected=()=>{active?.abort();clearRequestTimers();save(undefined);setOffline(true);fail(true);busy(false);};
  const read=async()=>{
   if(!alive||document.hidden||active)return;
   if(!navigator.onLine){disconnected();return;}
   setOffline(false);
   const req=new AbortController();active=req;
   const start=performance.now();
   delayed=setTimeout(()=>{if(alive&&!req.signal.aborted)setSlow(true);},2500);
   timeout=setTimeout(()=>req.abort(),10000);
   busy(true);
   try{
    const next=await api<Snapshot>('/system-status','GET',undefined,{},req.signal);
    if(!levels.includes(next?.state)||!next.services||!next.security)throw Error('Missing status');
    if(alive&&!req.signal.aborted){save(next);setSlow(performance.now()-start>=2500);fail(false);tick(Date.now());}
   }catch{if(alive){save(undefined);fail(true);setSlow(false);}}
   finally{clearRequestTimers();active=undefined;if(alive)busy(false);}
  };
  void read();
  const timer=setInterval(read,60000);
  // Expire old evidence even while a request is stalled or the tab was backgrounded.
  const age=setInterval(()=>{if(alive)tick(Date.now());},15000);
  document.addEventListener('visibilitychange',read);
  window.addEventListener('online',read);window.addEventListener('offline',disconnected);
  return()=>{alive=false;active?.abort();clearRequestTimers();clearInterval(timer);clearInterval(age);document.removeEventListener('visibilitychange',read);
   window.removeEventListener('online',read);window.removeEventListener('offline',disconnected);};
 },[revision]);
 const level=statusLevel(data,{error,offline,slow,now:clock}) as Level;
 const observed=currentStatus(data,clock) as Snapshot|undefined;
 return <Context.Provider value={{data:observed,error,loading,level,slow,offline,refresh:()=>setRevision(v=>v+1)}}>{children}</Context.Provider>;
}

export default function SystemIndicator({portal}:{portal:boolean}){
 const {language}=useApp(),el=language==='el';
 const {data,error,level,offline}=useSystem();
 const title=el?'Κατάσταση συστήματος':'System status';
 const status=offline?(el?'Η συσκευή είναι εκτός σύνδεσης':'Device offline'):error?(el?'Δεν επαληθεύτηκε η κατάσταση':'Status not verified'):!data?(el?'Έλεγχος…':'Checking…'):data.stale?(el?'Αναμονή νέου ελέγχου':'Awaiting a fresh check'):levelLabel(level,el);
 return <Link to={portal?'/portal/status':'/workspace/status'} className={'system-indicator is-'+level}
  aria-label={title+' · '+status} title={title+' · '+status} data-testid="system-indicator" data-state={level}>
  <LevelIcon level={level} size={19}/><span>{title}</span>
 </Link>;
}
