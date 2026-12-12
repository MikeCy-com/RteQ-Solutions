import React,{useState,useSyncExternalStore} from 'react';
import {Download} from 'lucide-react';
import {availableInstall,showInstall,subscribeToInstall} from '../app-mode';

export default function InstallRteQ({el}:{el:boolean}){
 const prompt=useSyncExternalStore(subscribeToInstall,availableInstall);
 const [help,setHelp]=useState(false);
 const apple=/iPhone|iPad|iPod/.test(navigator.userAgent)||
   (navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
 if(!prompt&&!apple&&!help)return null;
 return <>
  <button type="button" data-testid="install-rteq" onClick={()=>{
   if(prompt)showInstall().catch(()=>setHelp(true));
   else setHelp(value=>!value);
  }}><Download size={17}/>{el?'Εγκατάσταση RteQ':'Install RteQ'}</button>
  {help&&<p role="status" className="rq-install-help">{apple?
    (el?'Στο Safari πατήστε Κοινή χρήση → Προσθήκη στην οθόνη Αφετηρίας.':'In Safari, tap Share → Add to Home Screen.'):
    (el?'Επιλέξτε εγκατάσταση από το μενού του προγράμματος περιήγησης.':'Choose Install from your browser menu.')}</p>}
 </>;
}
