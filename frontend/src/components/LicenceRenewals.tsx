import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useApp} from '../context';
import {cLabel} from '../customer360-labels';
import {Button,Notice} from './Elements';
import './portal-devices.css';

export function Renewals({cid,canRequest,deviceTab}:{cid:string;canRequest:boolean;deviceTab?:string}){
 const {language}=useApp(),el=language==='el';
 const [days,setDays]=useState('30'),[page,setPage]=useState(0),[result,setResult]=useState<any>(null),[retry,setRetry]=useState(0);
 const path='/portal/licence-renewals?'+new URLSearchParams({customer_id:cid,days,skip:String(page*25)});
 useEffect(()=>{
  let live=true;setResult(null);
  api(path).then(value=>{if(live)setResult({path,value});}).catch(()=>{if(live)setResult({path,failed:true});});
  return()=>{live=false;};
 },[path,retry]);
 const response=result?.path===path?result:null;
 const list=response?.value;
 return <section className="device-renewals" data-testid="renewals">
  <header><h2>{el?'Ανανεώσεις αδειών':'Licence renewals'}</h2>
   <select aria-label={el?'Περίοδος':'Renewal window'} value={days} onChange={event=>{setDays(event.target.value);setPage(0);}}>
    {['7','30','60','90'].map(n=><option key={n} value={n}>{el?'Επόμενες':'Next'} {n} {el?'ημέρες':'days'}</option>)}
   </select></header>
  <small>{el?'Περιλαμβάνονται λήξεις των τελευταίων 90 ημερών.':'Includes licences expired in the last 90 days.'}</small>
  {response?.failed?<Notice>{el?'Οι ανανεώσεις δεν φορτώθηκαν.':'Could not load renewals.'}
   <Button variant="secondary small" onClick={()=>setRetry(value=>value+1)}>{el?'Επανάληψη':'Retry'}</Button></Notice>:
   !list?<p role="status">…</p>:list.items.length?list.items.map((row:any)=><article key={row.kind+':'+row.id}>
    <div><strong>{row.name}</strong><small>{cLabel(row.kind,language)} · {row.device_bound?
     [row.tool_name,row.serial_hint].filter(Boolean).join(' · ')||(el?'Άδεια συσκευής':'Device licence'):(el?'Λογαριασμός':'Account licence')}</small>
     {row.estimate&&<small data-testid="renewal-estimate">{el?'Εκτίμηση ανανέωσης':'Estimated renewal'} · {new Intl.NumberFormat(el?'el-GR':'en-GB',{style:'currency',currency:row.estimate.currency}).format(row.estimate.amount_minor/100)}
      {el?' · Αναμένεται επιβεβαίωση':' · Subject to confirmation'}</small>}</div>
    <span className={row.state}>{row.state==='expired'?(el?'Έληξε':'Expired'):(el?'Λήγει':'Expires')} <time dateTime={row.ends_at}>{row.ends_at.slice(0,10)}</time></span>
    {canRequest&&<Link className="text-link" to="/portal/support/new" state={{cid,fromDevices:true,deviceTab,renewal:{id:row.id,kind:row.kind}}}>
      {el?'Αίτηση ανανέωσης':'Request renewal'} →</Link>}
   </article>):<p>{el?'Δεν υπάρχουν ανανεώσεις για αυτή την περίοδο.':'No renewals in this period.'}</p>}
  {(page>0||list?.has_more)&&<footer>
   <Button variant="secondary small" disabled={!page} onClick={()=>setPage(value=>value-1)}>{el?'Προηγούμενη':'Previous'}</Button>
   <span>{el?'Σελίδα':'Page'} {page+1}</span>
   <Button variant="secondary small" disabled={!list?.has_more} onClick={()=>setPage(value=>value+1)}>{el?'Επόμενη':'Next'}</Button>
  </footer>}
 </section>;
}
