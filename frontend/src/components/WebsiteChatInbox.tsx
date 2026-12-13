import React,{useCallback,useEffect,useRef,useState} from 'react';
import {Image as ImageIcon,MessageCircle,RefreshCw,Send,Settings2} from 'lucide-react';
import {useLocation} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {chatGuides,guideCode} from '../chat-guides';
import AnswerRating from './AnswerRating';
import ChatTranscript from './ChatTranscript';
import './WebsiteChatInbox.css';

const initialSettings={enabled:true,timezone:'Europe/Nicosia',greeting:{en:'',el:''},display_name:{en:'RTEQ Solutions',el:'RTEQ Solutions'},business_hours:{en:'',el:''},store_address:{en:'',el:''},suggestions:{en:[],el:[]}};
export default function WebsiteChatInbox(){
 const{language,user,error}=useApp();const greek=language==='el';const route=useLocation();
 const[rows,setRows]=useState<any[]>([]),[selected,setSelected]=useState<any>(null),[reply,setReply]=useState(''),[busy,setBusy]=useState(false),[showSettings,setShowSettings]=useState(false),[settings,setSettings]=useState<any>(initialSettings),[settingsBusy,setSettingsBusy]=useState(false),[filter,setFilter]=useState(()=>new URLSearchParams(route.search).get('queue')==='waiting_agent'?'waiting_agent':'all');
 const admin=user.roles.some((role:string)=>['super_admin','admin'].includes(role));
 const canWrite=user.permissions?.includes('message.write')||
  (user.permissions?.includes('sales.view')&&user.roles.some((role:string)=>['sales_rep','sales_manager'].includes(role)));
 const [page,setPage]=useState(0),[loading,setLoading]=useState(false);
 const drafts=useRef(new Map<string,{text:string;request_id?:string}>());
 const current=useRef(''),listing=useRef(0),reading=useRef(0),sending=useRef(false);
 const readThrough=useRef(new Map<string,string>());
 const thread=useRef<HTMLDivElement>(null);
 const refresh=useCallback(async()=>{
  const seq=++listing.current;
  const params=new URLSearchParams({queue:filter,skip:String(page*120)});
  try{
   const next=await api<any[]>('/staff/website-chats?'+params);
   if(seq===listing.current)setRows(next);
  }catch(e){if(seq===listing.current)error(e);}
 },[error,filter,page]);
 const fetchThread=useCallback(async(id:string,quiet=false)=>{
  const seq=++reading.current;
  const path='/staff/website-chats/'+encodeURIComponent(id);
  try{
   const data=await api<any>(path);
   if(seq!==reading.current||current.current!==id)return;
   setSelected(data);
   const stamp=data.chat.last_message_at;
   if(stamp&&readThrough.current.get(id)!==stamp&&!document.hidden){
    const read=await api<any>(path+'/read?through='+encodeURIComponent(stamp),'POST');
    if(read?.ok&&current.current===id){
     readThrough.current.set(id,stamp);
     setRows(old=>old.map(row=>row.id===id&&row.last_message_at===stamp?{...row,unread:false}:row));
    }
   }
  }catch(e:any){
   if(seq!==reading.current||current.current!==id)return;
   if([401,403,404].includes(e.status)){
    current.current='';drafts.current.delete(id);setSelected(null);setReply('');void refresh();
   }
   if(!quiet||e.status===403)error(e);
  }finally{if(seq===reading.current)setLoading(false);}
 },[error,refresh]);
 const select=useCallback((id:string)=>{
  if(sending.current)return;
  current.current=id;setSelected(null);setReply(drafts.current.get(id)?.text||'');setLoading(true);
  void fetchThread(id);
 },[fetchThread]);
 useEffect(()=>{
  void refresh();
  const timer=window.setInterval(()=>{if(!document.hidden)void refresh();},15000);
  return()=>{window.clearInterval(timer);listing.current+=1;};
 },[refresh]);
 const linkId=new URLSearchParams(route.search).get('chat');
 const linked=useRef('');
 useEffect(()=>{
  if(!linkId){linked.current='';return;}
  if(linked.current!==linkId&&!busy){linked.current=linkId;select(linkId);}
 },[linkId,select,busy]);
 const selectedChatId=selected?.chat?.id;
 useEffect(()=>{
  if(!selectedChatId||busy)return;
  const timer=window.setInterval(()=>{if(!document.hidden)void fetchThread(selectedChatId,true);},10000);
  return()=>window.clearInterval(timer);
 },[selectedChatId,fetchThread,busy]);
 const lastTurn=selected?.messages?.[selected.messages.length-1]?.id;
 useEffect(()=>{const box=thread.current;if(box)box.scrollTop=box.scrollHeight;},[lastTurn,selectedChatId]);
 const loadSettings=async()=>{try{setSettings(await api<any>('/staff/website-chats/settings'));setShowSettings(true);}catch(e){error(e);}};
 const saveSettings=async(e:React.FormEvent)=>{e.preventDefault();setSettingsBusy(true);try{await api('/staff/website-chats/settings','PUT',{enabled:settings.enabled,display_name:settings.display_name||{},greeting:settings.greeting||{},business_hours:settings.business_hours||{},store_address:settings.store_address||{},timezone:settings.timezone||'Europe/Nicosia',suggestions:settings.suggestions||{}});setShowSettings(false);}catch(e){error(e);}finally{setSettingsBusy(false);}};
 const chat=selected?.chat,owner=chat?.assigned_user_id,mine=owner===user.id;
 const writable=canWrite&&chat?.status!=='closed';
 const canReply=writable&&(!owner||mine);
 const updateReply=(text:string)=>{
  if(!chat)return;
  if(text)drafts.current.set(chat.id,{text});else drafts.current.delete(chat.id);
  setReply(text);
 };
 const perform=async(action:'claim'|'release'|'reply')=>{
  if(!chat||sending.current||!writable)return;
  const id=chat.id,base='/staff/website-chats/'+encodeURIComponent(id);
  const assignment_revision=chat.assignment_revision||0;
  if(action==='reply'&&(!canReply||!reply.trim()))return;
  sending.current=true;reading.current+=1;setBusy(true);
  try{
   if(action==='reply'){
    const request_id=drafts.current.get(id)?.request_id||crypto.randomUUID();
    drafts.current.set(id,{text:reply,request_id});
    await api(base+'/reply','POST',{text:reply.trim(),request_id,assignment_revision});
    updateReply('');
   }else{
    await api(base+'/assignment','POST',{action,assignment_revision});
   }
  }catch(e){error(e);}
  finally{
   if(current.current===id)await fetchThread(id);
   void refresh();sending.current=false;setBusy(false);
  }
 };
 const send=(event:React.FormEvent)=>{event.preventDefault();void perform('reply');};
 const filtered=rows;
 const label=(status:string)=>status==='waiting_agent'?(greek?'Αναμονή εκπροσώπου':'Waiting for agent'):
  status==='human'?(greek?'Με εκπρόσωπο':'With agent'):status==='closed'?(greek?'Έκλεισε':'Closed'):'RTEQ AI';
 const changePage=(next:number)=>{setRows([]);setPage(next);};
 return <section className="rteq-chat-inbox" data-testid="website-chat-inbox">
  <header className="rteq-inbox-header"><div><h2><MessageCircle size={23}/>{greek?'Συνομιλίες ιστοσελίδας':'Website live chats'}</h2><p>{greek?'Μηνύματα επισκεπτών, αιτήματα προσφορών και μεταφορά σε εκπρόσωπο.':'Visitor conversations, quotations and live-agent handoffs.'}</p></div><div><button type="button" onClick={()=>void refresh()}><RefreshCw size={16}/>{greek?'Ανανέωση':'Refresh'}</button>{admin&&<button type="button" onClick={()=>void loadSettings()}><Settings2 size={16}/>{greek?'Ρυθμίσεις chat':'Chat settings'}</button>}</div></header>
  {showSettings&&<form className="rteq-inbox-settings" onSubmit={saveSettings}><h3>{greek?'Ρυθμίσεις βοηθού ιστοσελίδας':'Website assistant settings'}</h3><p>{greek?'Δηλώστε πραγματικό ωράριο και διεύθυνση πριν ο βοηθός τα κοινοποιήσει.':'Enter verified store hours and address before the assistant shares them.'}</p><label><input type="checkbox" checked={settings.enabled} onChange={e=>setSettings({...settings,enabled:e.target.checked})}/>{greek?'Ενεργοποίηση συνομιλίας':'Enable chat'}</label><div className="rteq-settings-grid">{(['en','el'] as const).map(lang=><div key={lang}><h4>{lang==='el'?'Ελληνικά':'English'}</h4><label>{greek?'Ωράριο':'Business hours'}<textarea rows={2} maxLength={600} value={settings.business_hours?.[lang]||''} onChange={e=>setSettings({...settings,business_hours:{...settings.business_hours,[lang]:e.target.value}})} placeholder={lang==='el'?'π.χ. Δευτέρα–Παρασκευή ...':'e.g. Mon–Fri ...'}/></label><label>{greek?'Διεύθυνση':'Store address'}<input maxLength={600} value={settings.store_address?.[lang]||''} onChange={e=>setSettings({...settings,store_address:{...settings.store_address,[lang]:e.target.value}})}/></label><label>{greek?'Μήνυμα υποδοχής':'Welcome message'}<textarea maxLength={600} rows={3} value={settings.greeting?.[lang]||''} onChange={e=>setSettings({...settings,greeting:{...settings.greeting,[lang]:e.target.value}})}/></label><label>{greek?'Προτεινόμενες ερωτήσεις (μία ανά γραμμή)':'Suggested questions (one per line)'}<textarea maxLength={500} rows={4} value={(settings.suggestions?.[lang]||[]).join('\n')} onChange={e=>setSettings({...settings,suggestions:{...settings.suggestions,[lang]:e.target.value.split('\n').filter(Boolean).slice(0,4)}})}/></label></div>)}</div><label>{greek?'Ζώνη ώρας':'Time zone'}<input value={settings.timezone||'Europe/Nicosia'} onChange={e=>setSettings({...settings,timezone:e.target.value})}/></label><div className="rteq-inbox-actions"><button type="button" onClick={()=>setShowSettings(false)}>{greek?'Άκυρο':'Cancel'}</button><button type="submit" disabled={settingsBusy}>{greek?'Αποθήκευση':'Save settings'}</button></div></form>}
  <div className="rteq-inbox-filters">
   <select aria-label={greek?'Φίλτρο συνομιλιών':'Filter website chats'} value={filter} onChange={e=>{setFilter(e.target.value);changePage(0);}}>
    <option value="all">{greek?'Όλες οι συνομιλίες':'All chats'}</option>
    <option value="waiting_agent">{greek?'Αναμονή · παλαιότερα πρώτα':'Waiting · oldest first'}</option>
    <option value="mine">{greek?'Οι συνομιλίες μου':'Assigned to me'}</option>
    <option value="key_quote">{greek?'Προσφορές κλειδιών':'Key quotes'}</option>
    <option value="product">{greek?'Ερωτήσεις προϊόντων':'Product questions'}</option>
   </select>
   <span>{rows.length} {greek?'συνομιλίες σε αυτή τη σελίδα':'chats on this page'}</span>
   {(page>0||rows.length===120)&&<div>
    <button type="button" disabled={!page} onClick={()=>changePage(page-1)}>{greek?'Προηγούμενη':'Previous'}</button>
    <button type="button" disabled={rows.length<120} onClick={()=>changePage(page+1)}>{greek?'Επόμενη':'Next'}</button>
   </div>}
  </div>
  <div className="rteq-inbox-columns"><aside className="rteq-inbox-list">{filtered.length?filtered.map(row=><button type="button" key={row.id} className={selected?.chat?.id===row.id?'active':''} disabled={busy} onClick={()=>select(row.id)} data-testid={'website-chat-'+row.id}><strong>{row.name}</strong><span>{row.subject||row.category}</span><small>{row.email||row.phone} · {label(row.status)}{row.assigned_user_id===user.id&&(greek?' · Δική μου':' · Mine')}</small>{row.unread&&<i/>}</button>):<p>{greek?'Δεν υπάρχουν συνομιλίες.':'No website chats yet.'}</p>}</aside>
   <article className="rteq-inbox-detail">{selected?<><div className="rteq-inbox-person"><h3>{selected.chat.name}</h3><p>{selected.chat.email||''}{selected.chat.email&&selected.chat.phone?' · ':''}{selected.chat.phone||''}</p><span>{selected.chat.category} · {label(chat.status)} · {chatGuides[guideCode(chat.guide_language)]?.name||(chat.language==='el'?'Ελληνικά':'English')}</span>{selected.chat.product_interest&&<p><strong>{greek?'Ενδιαφέρον προϊόντος:':'Product interest:'}</strong> <a href={selected.chat.product_interest.path} target="_blank" rel="noopener noreferrer">{selected.chat.product_interest.title}</a></p>}</div>
   {selected.key_quote&&<div className="rteq-inbox-quote"><strong>{greek?'Αίτημα προσφοράς κλειδιού':'Car key quotation'}</strong><p>{selected.key_quote.make} {selected.key_quote.model} · {selected.key_quote.year}</p><p>{selected.key_quote.notes}</p><a href={'/api/v1/staff/website-chats/'+selected.chat.id+'/key-image'} target="_blank" rel="noopener noreferrer"><ImageIcon size={16}/>{greek?'Προβολή φωτογραφίας κλειδιού':'View private key photograph'}</a></div>}
   <div className="rteq-chat-ownership" data-testid="chat-ownership">
    <strong>{mine?(greek?'Ανατέθηκε σε εσάς':'Assigned to you'):owner?(greek?'Ανατέθηκε σε άλλον εκπρόσωπο':'Assigned to another agent'):label(chat.status)}</strong>
    {!owner&&chat.status==='waiting_agent'&&chat.queued_at&&<time dateTime={chat.queued_at}>{new Date(chat.queued_at).toLocaleString(greek?'el-GR':'en-GB')}</time>}
    {writable&&!owner&&chat.status==='waiting_agent'&&<button type="button" disabled={busy} data-testid="chat-claim" onClick={()=>void perform('claim')}>{greek?'Ανάληψη':'Take chat'}</button>}
    {writable&&owner&&(admin||mine)&&<button type="button" disabled={busy} data-testid="chat-release" onClick={()=>void perform('release')}>{greek?'Επιστροφή στην ουρά':'Return to queue'}</button>}
   </div>
   <div className="rteq-inbox-thread" ref={thread}>
    <ChatTranscript key={chat.id} chatId={chat.id} audience="staff" language={language} messages={selected.messages||[]} hasEarlier={selected.has_earlier}
     renderTurn={(msg:any)=><div className={'rteq-inbox-turn '+(msg.role==='user'?'visitor':'staff')} key={msg.id}><small>{msg.role==='user'?selected.chat.name:msg.role==='agent'?msg.agent_name:'RTEQ AI'}</small><p>{msg.body}</p>{canWrite&&user.permissions?.includes('ai.verify')&&<AnswerRating staff chatId={chat.id} turn={msg} el={greek}/>}{(msg.links||[]).map((l:any)=><a key={l.path} href={l.path}>{l.title}</a>)}</div>}/>
   </div>
   {canReply&&<form onSubmit={send} className="rteq-inbox-reply">
    <textarea required maxLength={3000} disabled={busy} value={reply} onChange={e=>updateReply(e.target.value)} rows={3}
     aria-label={greek?'Απάντηση':'Reply'} placeholder={greek?'Απάντηση στον επισκέπτη…':'Reply to the website visitor…'}/>
    <button disabled={busy||!reply.trim()}><Send size={15}/>{greek?'Αποστολή':'Send reply'}</button>
   </form>}
   </>:<div className="rteq-inbox-empty"><MessageCircle size={35}/><p>{loading?(greek?'Φόρτωση…':'Loading…'):(greek?'Επιλέξτε μια συνομιλία.':'Select a chat to view its complete history.')}</p></div>}</article></div>
 </section>;
}
