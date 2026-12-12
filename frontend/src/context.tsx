import React,{createContext,useContext,useState,useEffect,useCallback} from 'react';
import {resolveRteqAccent} from './brand-accent';
import {api,setCsrf,ApiError,onSessionInvalidated} from './api';
import {toast} from 'sonner';
import {appMode,introDuration} from './app-mode';
type Language='en'|'el';
interface AppContext {config:any; user:any; loading:boolean; language:Language; setLanguage:(v:Language)=>void; t:(key:string)=>string; local:(v:any)=>string; refreshConfig:()=>Promise<void>; refreshUser:()=>Promise<void>; signIn:(data:any)=>void; signOut:()=>Promise<void>; error:(e:any)=>void;}
const Context=createContext<AppContext>(null!);
export const useApp=()=>useContext(Context);
export const AppProvider=({children}:{children:React.ReactNode})=>{
 const [config,setConfig]=useState<any>(null),[user,setUser]=useState<any>(null),[loading,setLoading]=useState(true);
 const [language,changeLanguage]=useState<Language>((localStorage.getItem('rteq-language') as Language)==='el'?'el':'en');
 const [failure,setFailure]=useState(false);
 const [intro,setIntro]=useState(introDuration>0);
 useEffect(()=>{
  if(!introDuration)return;
  const timer=window.setTimeout(()=>setIntro(false),introDuration);
  return ()=>window.clearTimeout(timer);
 },[]);
 const launching=appMode&&!failure&&(intro||loading||!config);
 React.useLayoutEffect(()=>{
  if(!launching)document.getElementById('rteq-launch')?.remove();
 },[launching]);
 useEffect(()=>{
  if(!appMode||!loading)return;
  const timeout=window.setTimeout(()=>setFailure(true),18000);
  return ()=>window.clearTimeout(timeout);
 },[loading]);
 const refreshConfig=useCallback(async()=>{setConfig(await api('/public/config'));},[]);
 const refreshUser=useCallback(async()=>{try{const d=await api('/auth/session');setUser(d.user);setCsrf(d.csrf||'');}catch(e){if(e instanceof ApiError&&e.status===401){setUser(null);setCsrf('');}else throw e;}},[]);
 useEffect(()=>onSessionInvalidated(()=>setUser(null)),[]);
 useEffect(()=>{Promise.all([refreshConfig(),refreshUser()]).catch(()=>setFailure(true)).finally(()=>setLoading(false));},[refreshConfig,refreshUser]);
 useEffect(()=>{document.documentElement.lang=language;localStorage.setItem('rteq-language',language);},[language]);
 useEffect(()=>{if(config)document.documentElement.style.setProperty('--accent',resolveRteqAccent(config.brand.accent));},[config]);
 const t=(key:string)=>config?.labels?.[language]?.[key]||config?.labels?.en?.[key]||key.replaceAll('_',' ');
 const local=(value:any)=>typeof value==='string'?value:value?.[language]||value?.en||'';
 const signIn=(d:any)=>{setUser(d.user);setCsrf(d.csrf);};
 const signOut=async()=>{await api('/auth/logout','POST');setUser(null);setCsrf('');};
 const error=(e:ApiError)=>toast.error(config?.labels?.[language]?.[`error.${e.code}`]||e.message);
 if(launching)return null;
 if(failure)return <div className="boot-screen"><p data-testid="connection-error">Connection unavailable / Μη διαθέσιμη σύνδεση</p><button data-testid="connection-retry" onClick={()=>window.location.reload()}>Retry / Επανάληψη</button></div>;
 if(!config)return <div className="boot-screen" data-testid="app-loading"><span className="loader"/></div>;
 return <Context.Provider value={{config,user,loading,language,setLanguage:changeLanguage,t,local,refreshConfig,refreshUser,signIn,signOut,error}}>{children}</Context.Provider>;
};
