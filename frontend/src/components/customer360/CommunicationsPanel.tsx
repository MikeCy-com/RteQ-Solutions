import React,{useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../../context';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,DateText} from '../Elements';
import {InlineError} from '../InlineError';
import {LinkedPanel} from './LinkedPanel';
import {ExpiryAlerts} from './ReviewAndAlerts';
import {cLabel} from '../../customer360-labels';
import './communications.css';

export function CommunicationsTimeline({cid,version=0,portal=false}:{cid:string;version?:number;portal?:boolean}){
 const{language}=useApp(),el=language==='el';
 const[rows,setRows]=useState<any[]>([]),[next,setNext]=useState<string|null>(null),[busy,setBusy]=useState(false),[loaded,setLoaded]=useState(false),[error,setError]=useState<any>(null);
 const generation=useRef(0);
 const load=async(cursor:string|null,request:number)=>{
  setBusy(true);setError(null);
  try{
   const page=await api(`/customers/${encodeURIComponent(cid)}/360/communications${cursor?`?cursor=${encodeURIComponent(cursor)}`:''}`);
   if(request!==generation.current)return;
   setRows(previous=>cursor?Array.from(new Map([...previous,...page.items].map(row=>[row.id,row])).values()):page.items);
   setNext(page.next_cursor);setLoaded(true);
  }catch(e){if(request===generation.current)setError(e);}
  finally{if(request===generation.current)setBusy(false);}
 };
 useResourceEffect(()=>{const request=++generation.current;setRows([]);setNext(null);setLoaded(false);load(null,request);return()=>{generation.current++;};},[cid,version]);
 const channels:Record<string,string>=el?{portal:'Μήνυμα πύλης',support:'Μήνυμα υποστήριξης',email:'Εισερχόμενο email'}:{portal:'Portal message',support:'Support message',email:'Incoming email'};
 const base=portal?'/portal':'/workspace';
 return <section className="c360-communications" aria-label={el?'Ιστορικό επικοινωνίας':'Communication timeline'}>
  <p className="c360-muted">{el?'Μηνύματα ορατά στον πελάτη, από το πιο πρόσφατο.':'Customer-visible messages, newest first.'}</p>
  <InlineError error={error} id="c360-communications-error"/>
  <ol className="c360-communication-list" data-testid="c360-communication-timeline">{rows.map(row=><li key={row.id} data-testid={`c360-communication-${row.id}`}>
   <div className="c360-communication-meta"><span>{channels[row.channel]||row.channel}</span><span>{row.author_name}</span><time><DateText value={row.occurred_at}/></time></div>
   <details><summary>{row.subject}</summary><p className="c360-communication-body">{row.body}</p>
    <Link className="btn secondary small" to={row.thread_type==='ticket'?`${base}/support/${encodeURIComponent(row.thread_id)}`:`${base}/messages?conversation=${encodeURIComponent(row.thread_id)}`}>
     {row.thread_type==='ticket'?(el?'Άνοιγμα αιτήματος υποστήριξης':'Open support request'):(el?'Άνοιγμα συνομιλίας':'Open conversation')}
    </Link>
   </details>
  </li>)}</ol>
  {loaded&&!rows.length&&<p data-testid="c360-communications-empty">{cLabel('no_records',language)}</p>}
  {busy&&<p role="status">{el?'Φόρτωση μηνυμάτων…':'Loading messages…'}</p>}
  {error&&!loaded&&<Button variant="secondary" onClick={()=>load(null,generation.current)}>{el?'Δοκιμάστε ξανά':'Try again'}</Button>}
  {next&&<Button variant="secondary" disabled={busy} data-testid="c360-more-communications" onClick={()=>load(next,generation.current)}>{cLabel('load_more',language)}</Button>}
 </section>;
}

export function CommunicationsPanel(props:{cid:string;version:number;options:any;refresh:()=>void}){
 const{language}=useApp(),[tab,setTab]=useState('timeline');
 return <>
  <div className="c360-subnav" aria-label={cLabel('communications',language)}>
   <button aria-pressed={tab==='timeline'} className={tab==='timeline'?'active':''} onClick={()=>setTab('timeline')}>{language==='el'?'Ιστορικό':'Timeline'}</button>
   <button aria-pressed={tab==='conversations'} className={tab==='conversations'?'active':''} onClick={()=>setTab('conversations')}>{language==='el'?'Συνομιλίες πύλης':'Portal conversations'}</button>
  </div>
  {tab==='timeline'?<><h2>{cLabel('communications',language)}</h2><ExpiryAlerts cid={props.cid} version={props.version}/><CommunicationsTimeline cid={props.cid} version={props.version}/></>:<LinkedPanel {...props} domain="communications"/>}
 </>;
}
