import React,{createContext,useContext,useState} from 'react';
import {Activity,AlertTriangle,CircleX} from 'lucide-react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {useApp} from '../context';
import './system-indicator.css';

export type Level='operational'|'warning'|'unavailable';
export type Reading={state:Level;reason:string;ms:number|null};
export type Snapshot={at:string|null;stale:boolean;state:Level;services:Record<string,Reading>;
 operations:boolean;security:{email:boolean;mfa:boolean;session:boolean;recovery:boolean}};
type State={data?:Snapshot;slow?:boolean;level:Level;error:boolean;loading:boolean;refresh:()=>void};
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
 const [revision,setRevision]=useState(0),[slow,setSlow]=useState(false);
 useResourceEffect(()=>{
  let alive=true,active:AbortController|undefined;
  const unavailable=()=>{active?.abort();save(undefined);fail(true);busy(false);};
  const read=async()=>{
   if(!alive||document.hidden||active)return;
   if(!navigator.onLine){unavailable();return;}
   const req=new AbortController();active=req;
   const start=performance.now();
   const delayed=setTimeout(()=>{if(alive&&!req.signal.aborted)setSlow(true);},2500);
   const timeout=setTimeout(()=>req.abort(),10000);
   busy(true);
   try{
    const next=await api<Snapshot>('/system-status','GET',undefined,{},req.signal);
    if(!levels.includes(next?.state)||!next.services||!next.security)throw Error('Missing status');
    if(alive&&!req.signal.aborted){save(next);setSlow(performance.now()-start>=2500);fail(false);}
   }catch{if(alive)unavailable();}
   finally{clearTimeout(delayed);clearTimeout(timeout);active=undefined;if(alive)busy(false);}
  };
  void read();
  const timer=setInterval(read,60000);
  document.addEventListener('visibilitychange',read);
  window.addEventListener('online',read);window.addEventListener('offline',unavailable);
  return()=>{alive=false;active?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',read);
   window.removeEventListener('online',read);window.removeEventListener('offline',unavailable);};
 },[revision]);
 const level=error||data?.state==='unavailable'?'unavailable':data?.stale||slow?'warning':data?.state||'warning';
 return <Context.Provider value={{data,error,loading,level,slow,refresh:()=>setRevision(v=>v+1)}}>{children}</Context.Provider>;
}

export default function SystemIndicator({portal}:{portal:boolean}){
 const {language}=useApp(),el=language==='el';
 const {data,error,level}=useSystem();
 const title=el?'Κατάσταση συστήματος':'System status';
 const status=error?(el?'Αδυναμία σύνδεσης':'Cannot reach status service'):!data?(el?'Έλεγχος…':'Checking…'):levelLabel(level,el);
 return <Link to={portal?'/portal/status':'/workspace/status'} className={'system-indicator is-'+level}
  aria-label={title+' · '+status} title={title+' · '+status} data-testid="system-indicator" data-state={level}>
  <LevelIcon level={level} size={19}/><span>{title}</span>
 </Link>;
}
