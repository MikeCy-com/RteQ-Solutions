import React,{useCallback,useEffect,useRef,useState} from 'react';
import {Cable,CheckCircle2,CloudUpload,FileCheck2,RefreshCw,WifiOff} from 'lucide-react';
import {uploadFileWithProgress} from '../api';
import './FileTransferCard.css';

type Props={
 orderId:string;
 role:'input'|'output';
 category:string;
 itemId?:string;
 disabled?:boolean;
 language:string;
 onUploaded:()=>void|Promise<void>;
 onError:(error:unknown)=>void;
 testId:string;
 inputTestId?:string;
};
const TYPES=['bin','ori','mod','txt','csv','log','pdf','png','jpg','jpeg','webp'];
const LIMIT=20*1024*1024;
const validFile=(file:File)=>file.size>0&&file.size<=LIMIT&&TYPES.includes(file.name.split('.').pop()?.toLowerCase()||'');

/** Keep the binary in browser memory only when a user explicitly chooses Retry. */
export default function FileTransferCard({orderId,role,category,itemId,disabled=false,language,onUploaded,onError,testId,inputTestId}:Props){
 const el=language==='el';
 const[online,setOnline]=useState(()=>typeof navigator==='undefined'||navigator.onLine!==false);
 const[dragging,setDragging]=useState(false);
 const[phase,setPhase]=useState<'idle'|'uploading'|'scanning'|'offline'|'error'>('idle');
 const[progress,setProgress]=useState(0);
 const[fileName,setFileName]=useState('');
 const[hint,setHint]=useState('');
 const[pending,setPending]=useState<File|null>(null);
 const aborter=useRef<AbortController|null>(null);
 const input=useRef<HTMLInputElement|null>(null);
 useEffect(()=>{
  const connected=()=>{setOnline(true);setPhase(current=>current==='offline'?'error':current);};
  const disconnected=()=>{setOnline(false);setPhase(current=>current==='idle'?'offline':current);};
  window.addEventListener('online',connected);window.addEventListener('offline',disconnected);
  return()=>{window.removeEventListener('online',connected);window.removeEventListener('offline',disconnected);aborter.current?.abort();};
 },[]);
 const handle=useCallback(async(file:File)=>{
  if(aborter.current)return;
  setFileName(file.name);
  if(!validFile(file)){
   setPhase('error');setPending(null);
   const ext=file.name.split('.').pop()?.toLowerCase();
   const isToolArchive=ext==='zip'||ext==='bak'||ext==='rar'||ext==='7z';
   setHint(isToolArchive
    ?(el?'Τα κρυπτογραφημένα αρχεία Slave/backup ZIP ή BAK δεν υποστηρίζονται ακόμη. Επικοινωνήστε με την ομάδα μας· μην αλλάξετε απλώς την επέκταση του αρχείου.':'Encrypted Slave/backup ZIP or BAK archives are not supported yet. Contact our file desk; do not rename the file extension.')
    :(el?'Επιλέξτε αρχείο έως 20 MB: BIN, ORI, MOD, TXT, CSV, LOG, PDF, PNG, JPG ή WebP.':'Choose a file under 20 MB: BIN, ORI, MOD, TXT, CSV, LOG, PDF, PNG, JPG or WebP.'));
   return;
  }
  if(disabled)return;
  aborter.current?.abort();
  const controller=new AbortController();aborter.current=controller;
  setPending(file);setPhase('uploading');setProgress(0);setHint('');
  try{
   await uploadFileWithProgress(
    `/file-orders/${encodeURIComponent(orderId)}/upload`,
    file,role,{category,...(itemId?{item_id:itemId}:{})},
    percent=>setProgress(percent),controller.signal);
   setPending(null);setPhase('scanning');
  }catch(err:any){
   if(controller.signal.aborted)return;
   const lost=err?.code==='NETWORK';
   setPhase(lost?'offline':'error');
   setHint(err?.message|| (el?'Αποτυχία μεταφόρτωσης. Δοκιμάστε ξανά.':'Upload failed. Try again.'));
   onError(err);
   return;
  }finally{
   if(aborter.current===controller)aborter.current=null;
  }
  // The server has already accepted the upload here. Failure to reload
  // the order must never be reported as an upload failure or trigger a
  // second version to be uploaded by mistake.
  try{
   await onUploaded();
  }catch(err:any){
   setHint(el?'Το αρχείο παραλήφθηκε, αλλά η ενημέρωση της κατάστασης απέτυχε. Πατήστε Ανανέωση κατάστασης.':'File received, but its status could not be refreshed. Use Refresh status to check the order.');
   onError(err);
  }
 },[category,disabled,el,itemId,onError,onUploaded,orderId,role]);
 const pick=(file?:File)=>{if(file)void handle(file);};
 const connectionHint=!online&&phase!=='uploading'&&phase!=='scanning';
 const disconnected=phase==='offline'||connectionHint;
 const title=role==='input'
  ?(el?'Μεταφόρτωση αρχικού αρχείου ECU / TCU':'Upload your original ECU / TCU read')
  :(el?'Μεταφόρτωση επεξεργασμένου αρχείου':'Upload modified file version');
 const help=role==='input'
  ?(el?'Χρησιμοποιήστε το αρχικό αρχείο από το εργαλείο ανάγνωσης. Μην το μετονομάζετε ή το μετατρέπετε.':'Use the original read exported by your tuning tool. Do not rename or convert its format.')
  :(el?'Το νέο αρχείο αποθηκεύεται στην ίδια παραγγελία και στο επιλεγμένο αντικείμενο υπηρεσίας.':'The new version stays attached to this order and the selected service item.');
 return <section className={`file-transfer-card${dragging?' is-dragging':''}${disconnected?' is-offline':''}`} data-testid={testId} aria-label={title}>
  <div className="file-transfer-scene" aria-hidden="true">
   <span className="file-transfer-device"><Cable size={27}/></span>
   <span className="file-transfer-line"><i/><i/><i/></span>
   <span className="file-transfer-cloud">{disconnected?<WifiOff size={29}/>:phase==='scanning'?<FileCheck2 size={29}/>:<CloudUpload size={29}/>}</span>
  </div>
  <div className="file-transfer-copy">
   <h3>{phase==='offline'?(el?'Η μεταφορά διακόπηκε':'Connection interrupted'):connectionHint?(el?'Ίσως είστε εκτός σύνδεσης':'Connection may be unavailable'):phase==='scanning'?(el?'Το αρχείο παραλήφθηκε — ελέγχεται':'File received — safety check in progress'):title}</h3>
   <p>{phase==='offline'?(el?'Η παραγγελία παραμένει αποθηκευμένη. Ελέγξτε τη σύνδεση και πατήστε Επανάληψη.':'Your order remains saved. Check your connection, then choose Retry.'):connectionHint?(el?'Ο φυλλομετρητής αναφέρει πιθανή αποσύνδεση. Μπορείτε ακόμη να δοκιμάσετε τη μεταφόρτωση.':'Your browser reports possible offline status. You can still attempt the upload.'):phase==='scanning'?(el?'Θα είναι διαθέσιμο μόνο αφού ολοκληρωθεί ο έλεγχος ασφαλείας.':'Your file remains quarantined until the security scan is complete.'):help}</p>
  </div>
  {phase==='uploading'&&<div className="file-transfer-progress" aria-live="polite"><div className="file-transfer-progress-label"><span>{el?'Μεταφόρτωση':'Uploading'}: {fileName}</span><strong>{progress}%</strong></div><progress value={progress} max={100} aria-label={el?'Πρόοδος μεταφόρτωσης':'File upload progress'}/></div>}
  {hint&&<p className="file-transfer-warning" role="alert">{hint}</p>}
  {pending&&(phase==='offline'||phase==='error')&&<button type="button" className="file-transfer-retry" disabled={disabled} data-testid={testId+'-retry'} onClick={()=>void handle(pending)}><RefreshCw size={16}/>{el?'Επανάληψη μεταφόρτωσης':'Retry upload'} — {pending.name}</button>}
  {phase==='scanning'&&<p className="file-transfer-scan" role="status"><CheckCircle2 size={17}/>{el?'Επιτυχής μεταφόρτωση. Περιμένετε τον έλεγχο αρχείου.':'Upload complete. Await file scan clearance.'}</p>}
  <label className={`file-transfer-drop${disabled?' is-disabled':''}`} onDragOver={e=>{e.preventDefault();if(!disabled)setDragging(true);}} onDragLeave={e=>{e.preventDefault();setDragging(false);}} onDrop={e=>{e.preventDefault();setDragging(false);if(!disabled)pick(e.dataTransfer.files?.[0]);}}>
   <span>{el?'Επιλέξτε αρχείο ή σύρετέ το εδώ':'Choose a file or drag it here'}</span>
   <small>{el?'Έως 20 MB • BIN, ORI, MOD, TXT, CSV, LOG, PDF, PNG, JPG, WebP':'Up to 20 MB • BIN, ORI, MOD, TXT, CSV, LOG, PDF, PNG, JPG, WebP'}</small>
   <input ref={input} type="file" data-testid={inputTestId||testId+'-input'} accept=".bin,.ori,.mod,.txt,.csv,.log,.pdf,.png,.jpg,.jpeg,.webp" disabled={disabled||phase==='uploading'} onChange={e=>{pick(e.target.files?.[0]);e.target.value='';}}/>
  </label>
 </section>;
}
