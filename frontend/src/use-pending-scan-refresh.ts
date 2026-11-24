import {useEffect,useLayoutEffect,useRef} from 'react';

/** Keep scan-gated file badges current while the user views the record.
 * Only polls when at least one quarantined asset is present. Skips hidden
 * tabs, prevents overlapping requests, and stops when assets become clean or
 * the component unmounts. Transient polling failures are ignored; explicit
 * manual actions still surface their own errors.
 */
export function usePendingScanRefresh(pending:boolean,refresh:()=>Promise<unknown>,resourceKey:string){
 const latest=useRef(refresh);
 useLayoutEffect(()=>{latest.current=refresh;});
 useEffect(()=>{
  if(!pending)return;
  let active=true,inFlight=false;
  const timer=window.setInterval(()=>{
   if(!active||inFlight||document.visibilityState==='hidden')return;
   inFlight=true;
   Promise.resolve().then(()=>latest.current()).catch(()=>{}).finally(()=>{inFlight=false;});
  },15000);
  return ()=>{active=false;window.clearInterval(timer);};
 },[pending,resourceKey]);
}
