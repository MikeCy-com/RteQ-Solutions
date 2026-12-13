import React,{useEffect,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,download} from '../api';
import {useApp} from '../context';
import {cLabel} from '../customer360-labels';
import {Button,Field,Notice} from './Elements';

export function AccountActivity({cid,register}:{cid:string;register:boolean}){
 const {language,error}=useApp(),el=language==='el';
 const t=(en:string,gr:string)=>el?gr:en;
 const [open,setOpen]=useState(false),[data,setData]=useState<any>(),[retry,setRetry]=useState(0);
 useEffect(()=>{
  if(!open)return;
  let live=true;setData(undefined);
  api('/portal/account-activity?customer_id='+encodeURIComponent(cid)).then(result=>{if(live)setData(result);})
   .catch(()=>{if(live)setData({failed:true});});
  return()=>{live=false;};
 },[cid,open,retry]);
 return <section className="account-activity">
  {register&&<RegisterDevice cid={cid}/>}
  <details onToggle={event=>setOpen(event.currentTarget.open)}>
   <summary data-testid="account-history">{t('Downloads and recent activity','Λήψεις και πρόσφατη δραστηριότητα')}</summary>
   {open&&(!data?<p role="status">…</p>:data.failed?<Notice>{t('Could not load activity.','Αδυναμία φόρτωσης.')}
    <Button onClick={()=>setRetry(x=>x+1)}>{t('Retry','Επανάληψη')}</Button></Notice>:<>
    <h3>{t('Software and documents','Λογισμικό και έγγραφα')}</h3>
    {!data.downloads.length&&<p>{t('No files available yet.','Δεν υπάρχουν διαθέσιμα αρχεία.')}</p>}
    {data.downloads.map((row:any)=>row.kind==='document'?
     <button type="button" className="text-link" key={'doc'+row.id} onClick={()=>download('/customers/'+encodeURIComponent(cid)+'/360/documents/'+encodeURIComponent(row.id)+'/download',row.title).catch(error)}>{row.title} ↓</button>:
     <a key={'vendor'+row.id} className="text-link" href={row.url} target="_blank" rel="noopener noreferrer">{t('Software','Λογισμικό')} · {row.title} · {new URL(row.url).hostname} ↗</a>)}
    <h3>{t('Recent orders and licence changes','Πρόσφατες παραγγελίες και αλλαγές αδειών')}</h3>
    {!data.events.length&&<p>{t('No activity yet.','Καμία δραστηριότητα.')}</p>}
    <ol>{data.events.map((row:any,i:number)=><li key={i}><time dateTime={row.at}>{row.at.slice(0,10)}</time>
     {row.kind==='order'?<Link className="text-link" to={'/portal/shop/orders?order_id='+encodeURIComponent(row.id)}>{t('Order','Παραγγελία')} · {row.name}</Link>:
     <span>{cLabel(row.action,language)} · {row.name}</span>}</li>)}</ol>
   </>)}
  </details>
 </section>;
}

function RegisterDevice({cid}:{cid:string}){
 const {language,error}=useApp(),el=language==='el';
 const t=(en:string,gr:string)=>el?gr:en;
 const [brand,setBrand]=useState(''),[name,setName]=useState(''),[serial,setSerial]=useState('');
 const [busy,setBusy]=useState(false),[ticket,setTicket]=useState<any>(),[failed,setFailed]=useState(false);
 const key=useRef(''),locked=useRef(false);
 const detector=(window as any).BarcodeDetector;
 const scan=async(file:File)=>{
  setBusy(true);setFailed(false);
  try{
   if(file.size>10000000)throw Error();
   const bitmap=await createImageBitmap(file);
   try{
    const codes=await new detector({formats:['qr_code']}).detect(bitmap);
    const value=codes.length===1?String(codes[0].rawValue).trim():'';
    if(!/^[A-Za-z0-9][A-Za-z0-9._/ -]{1,159}$/.test(value))throw Error();
    key.current='';setSerial(value);
   }finally{bitmap.close();}
  }catch{setFailed(true);}finally{setBusy(false);}
 };
 return <details>
  <summary data-testid="register-device">{t('Register a device','Καταχώριση συσκευής')}</summary>
  {ticket?<Link className="text-link" to={'/portal/support/'+encodeURIComponent(ticket.id)}>{t('Awaiting staff verification','Αναμονή ελέγχου από το προσωπικό')} · {ticket.ticket_no} →</Link>:
  <form onChange={()=>{key.current='';}} onSubmit={async event=>{
   event.preventDefault();if(locked.current||busy)return;
   locked.current=true;setBusy(true);
   try{
    if(!key.current)key.current=crypto.randomUUID();
    setTicket(await api('/portal/device-requests/'+encodeURIComponent(cid),'POST',{language:el?'el':'en',brand,name,serial_number:serial,request_id:key.current}));
    setSerial('');
   }catch(e){error(e);}finally{setBusy(false);locked.current=false;}
  }}>
   <fieldset disabled={busy}>
    <Field label={t('Brand','Μάρκα')}><input required maxLength={60} value={brand} onChange={e=>setBrand(e.target.value)}/></Field>
    <Field label={t('Device model','Μοντέλο συσκευής')}><input required minLength={2} maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></Field>
    {detector&&<Field label={t('Scan serial QR from photo','Σάρωση QR σειριακού από φωτογραφία')}><input type="file" accept="image/*" capture="environment"
      onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void scan(file);}}/></Field>}
    {failed&&<p role="alert">{t('Cannot read this QR. Enter the serial number below.','Μη αναγνώσιμο QR. Πληκτρολογήστε τον σειριακό αριθμό.')}</p>}
    <Field label={t('Serial number','Σειριακός αριθμός')}><input required autoComplete="off" minLength={2} maxLength={160} value={serial} onChange={e=>setSerial(e.target.value)}/></Field>
    <small>{t('Check the serial before sending. Staff verify ownership before adding a device. No licence is activated.','Ελέγξτε τον σειριακό. Το προσωπικό επιβεβαιώνει την ιδιοκτησία. Δεν ενεργοποιείται άδεια.')}</small>
    <Button type="submit">{t('Send for verification','Αποστολή για έλεγχο')}</Button>
   </fieldset>
  </form>}
 </details>;
}
