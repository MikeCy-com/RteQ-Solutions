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


function CustomerWebsiteChats({cid}:{cid:string}){
 const{language}=useApp(),el=language==='el';
 const[rows,setRows]=useState<any[]>([]),[selected,setSelected]=useState<string|null>(null),
 [messages,setMessages]=useState<any[]>([]),[loading,setLoading]=useState(false),[error,setError]=useState<any>(null);
 useResourceEffect(()=>{
  let active=true;setError(null);setSelected(null);setMessages([]);
  api<{conversations:any[]}>(`/customers/${encodeURIComponent(cid)}/360/website-chats`)
   .then(result=>{if(active)setRows(result.conversations||[]);})
   .catch(reason=>{if(active)setError(reason);});
  return()=>{active=false;};
 },[cid]);
 const inspect=async(id:string)=>{
  setSelected(id);setMessages([]);setError(null);setLoading(true);
  try{const result=await api<{messages:any[]}>(`/customers/${encodeURIComponent(cid)}/360/website-chats/${encodeURIComponent(id)}`);setMessages(result.messages||[]);}
  catch(reason){setError(reason);}finally{setLoading(false);}
 };
 return <section className="c360-website-chats" aria-label={el?'Συνομιλίες ιστοσελίδας':'Website chat history'} data-testid="c360-website-chats">
  <h2>{el?'Ιστορικό συνομιλιών ιστοσελίδας':'Website chat history'}</h2>
  <p className="c360-muted">{el?'Μόνο συνομιλίες που δημιουργήθηκαν με σύνδεση στον λογαριασμό και συνδέθηκαν με αυτόν τον πελάτη.':'Only signed-in website conversations associated with this customer account appear here.'}</p>
  <InlineError error={error} id="c360-website-chat-error"/>
  {!rows.length&&!error&&<p className="c360-muted">{el?'Δεν υπάρχουν αποθηκευμένες συνομιλίες.':'No account-linked website chats yet.'}</p>}
  <div className="c360-website-chat-list">{rows.map(item=><button type="button" key={item.id} className={selected===item.id?'active':''}
   data-testid={`c360-website-chat-${item.id}`} onClick={()=>void inspect(item.id)}>
    <strong>{item.subject&&item.subject!=='Website chat'?item.subject:(el?'Συνομιλία RTEQ':'RTEQ website chat')}</strong>
    <span><DateText value={item.created_at}/></span>
   </button>)}</div>
  {loading&&<p role="status">{el?'Φόρτωση συνομιλίας…':'Loading conversation…'}</p>}
  {selected&&<div className="c360-website-chat-thread" data-testid="c360-website-chat-messages">
   {messages.map(item=><article key={item.id} className={item.role==='user'?'visitor':'assistant'}>
    <small>{item.role==='user'?(el?'Πελάτης':'Customer'):(item.agent_name||'RTEQ')}</small>
    <p>{item.body}</p>
   </article>)}
  </div>}
 </section>;
}

export function CommunicationsPanel(props:{cid:string;version:number;options:any;refresh:()=>void}){
 const{language}=useApp(),[tab,setTab]=useState('timeline');
 return <>
  <div className="c360-subnav" aria-label={cLabel('communications',language)}>
   <button aria-pressed={tab==='timeline'} className={tab==='timeline'?'active':''} onClick={()=>setTab('timeline')}>{language==='el'?'Ιστορικό':'Timeline'}</button>
   <button aria-pressed={tab==='conversations'} className={tab==='conversations'?'active':''} onClick={()=>setTab('conversations')}>{language==='el'?'Συνομιλίες πύλης':'Portal conversations'}</button>
   <button data-testid="c360-website-chat-tab" aria-pressed={tab==='website'} className={tab==='website'?'active':''} onClick={()=>setTab('website')}>{language==='el'?'Συνομιλίες ιστοσελίδας':'Website chats'}</button>
  </div>
  {tab==='timeline'?<><h2>{cLabel('communications',language)}</h2><ExpiryAlerts cid={props.cid} version={props.version}/><CommunicationsTimeline cid={props.cid} version={props.version}/></>:tab==='website'?<CustomerWebsiteChats cid={props.cid}/>:<LinkedPanel {...props} domain="communications"/>}
 </>;
}
