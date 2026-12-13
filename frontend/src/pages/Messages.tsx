import React,{useCallback,useEffect,useState} from 'react';
import {useResourceEffect} from '../hooks';
import {useLocation} from 'react-router-dom';
import {Plus,Send,MessageSquare} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {PageHeading,Button,Field,Modal,FormActions,Empty,Tabs,DateText,Badge} from '../components/Elements';
import {CommunicationsTimeline} from '../components/customer360/CommunicationsPanel';
import WebsiteChat from '../components/WebsiteChat';
import WebsiteChatInbox from '../components/WebsiteChatInbox';

export default function Messages(){
 const{t,error,language,user}=useApp();const location=useLocation();const portal=location.pathname.startsWith('/portal');
 const requestedTab=new URLSearchParams(location.search).get('tab');
 const chatOnly=portal&&(user?.account_type==='individual'||(user?.account_type==='business'&&user.business_approval_state!=='approved'));
 const initialTab=chatOnly?'assistant':portal&&new URLSearchParams(location.search).has('conversation')?'messages':portal&&!['timeline','messages'].includes(requestedTab||'')?'assistant':requestedTab==='timeline'?'timeline':requestedTab==='website'&&!portal?'website':requestedTab==='live'&&!portal?'live':'messages';
 const[rows,setRows]=useState<any[]>([]),[customers,setCustomers]=useState<any[]>([]),[tab,setTab]=useState(initialTab),[selected,setSelected]=useState<any>(null),[open,setOpen]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[f,setF]=useState({customer_id:'',subject:'',body:''});
 const[accounts,setAccounts]=useState<any[]>([]),[timelineCid,setTimelineCid]=useState(''),[timelineVersion,setTimelineVersion]=useState(0);
 const load=()=>{if(tab==='live'||tab==='assistant')return Promise.resolve();if(tab==='timeline'){setTimelineVersion(value=>value+1);return Promise.resolve();}return api(tab==='messages'?'/conversations':'/admin/enquiries').then(setRows).catch(error);};
 useResourceEffect(()=>{load();setSelected(null);if(!portal)api('/customers').then(setCustomers).catch(error);},[tab,portal]);
 useResourceEffect(()=>{if(chatOnly)return;let current=true;api('/conversations/accounts').then(values=>{if(!current)return;setAccounts(values);setTimelineCid(previous=>values.some((row:any)=>row.id===previous)?previous:values[0]?.id||'');}).catch(error);return()=>{current=false;};},[portal,chatOnly]);
 useEffect(()=>{setTab(initialTab);},[initialTab,location.pathname,location.search]);
 const select=useCallback(async(row:any)=>{
  try{
   if(tab==='messages'){
    const detail=await api('/conversations/'+row.id);await api('/conversations/'+row.id+'/read','POST');setSelected(detail);
   }else{
    const detail=await api(`/admin/enquiries/${row.id}/read`,'POST');setSelected(detail);setRows(old=>old.map(item=>item.id===detail.id?detail:item));
   }
  }catch(e){error(e);}
 },[tab,error]);
 useEffect(()=>{
  if(tab==='timeline'||tab==='assistant'||tab==='live')return;
  const params=new URLSearchParams(location.search),targetId=tab==='messages'?params.get('conversation'):params.get('enquiry');
  const target=targetId&&rows.find(row=>row.id===targetId);
  if(target&&selected?.id!==target.id)select(target);
 },[location.search,rows,tab,selected?.id,select]);
 return <>
  <PageHeading title={portal?(language==='el'?'Βοηθός AI RTEQ':'RTEQ AI Assistant'):t('messages')} subtitle={portal?(language==='el'?'Συνομιλήστε με τον βοηθό ή την ομάδα μας.':'Ask a question or talk to the RTEQ team.'):t('support_subtitle')} action={tab==='live'||tab==='assistant'||chatOnly?undefined:<Button data-testid="new-conversation" onClick={()=>setOpen(true)}><Plus size={17}/>{t('new_message')}</Button>}/>
  {!chatOnly&&<Tabs items={[...(portal?[{id:'assistant',label:language==='el'?'Βοηθός και εκπρόσωπος':'Assistant & live agent'}]:[]),{id:'messages',label:language==='el'?'Συνομιλίες':'Conversations'},{id:'timeline',label:language==='el'?'Ιστορικό επικοινωνίας':'Communication timeline'},...(!portal?[{id:'website',label:t('website')},{id:'live',label:language==='el'?'Ζωντανό chat ιστοσελίδας':'Website live chat'}]:[])]} value={tab} onChange={setTab}/>}
  {portal&&<div hidden={!chatOnly&&tab!=='assistant'}><WebsiteChat key={user?.id} inline portalMode/></div>}
  {chatOnly||tab==='assistant'?null:tab==='live'?<WebsiteChatInbox key={user?.id}/>:tab==='timeline'?<section>
   <Field label={t('customer')}><select aria-label={t('customer')} data-testid="communication-account" value={timelineCid} onChange={e=>setTimelineCid(e.target.value)}>{accounts.map(row=><option key={row.id} value={row.id}>{row.business_name}</option>)}</select></Field>
   {timelineCid?<CommunicationsTimeline key={timelineCid} cid={timelineCid} portal={portal} version={timelineVersion}/>:<Empty/>}
  </section>:<div className="inbox-layout">
   <aside className="inbox-list">{rows.length?rows.map(row=><button key={row.id} data-testid={`conversation-${row.id}`} className={selected?.id===row.id?'selected':''} onClick={()=>select(row)}><span className="inbox-initial">{(row.customer_name||row.name||row.subject).slice(0,1)}</span><span><strong>{row.subject}</strong><small>{row.customer_name||row.email}<br/><DateText value={row.created_at}/></small></span>{tab==='website'&&!row.read_at&&<Badge value="new"/>}</button>):<Empty/>}</aside>
   <section className="inbox-detail">{selected?<><div className="inbox-detail-header"><h2 data-testid="conversation-subject">{selected.subject}</h2><span>{selected.customer_name||selected.email}</span></div><div className="conversation-messages">{tab==='website'?<div className="message-bubble"><strong>{selected.name}</strong><p data-testid="website-enquiry-body">{selected.message}</p></div>:selected.messages.map((item:any)=><div className="message-bubble" data-testid={`conversation-message-${item.id}`} key={item.id}><strong>{item.author_name}</strong><p>{item.body}</p><small><DateText value={item.created_at}/></small></div>)}</div>{tab==='messages'&&<form className="message-composer" onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api(`/conversations/${selected.id}/messages`,'POST',{body:message,internal:false});setMessage('');await select(selected);toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);}}}><textarea data-testid="conversation-reply" required rows={3} value={message} onChange={e=>setMessage(e.target.value)} placeholder={t('message')}/><Button data-testid="conversation-send" disabled={busy}>{t('send')}<Send size={16}/></Button></form>}</>:<div className="inbox-empty"><MessageSquare size={45} strokeWidth={1}/><h2>{t('messages')}</h2><p>{t('no_records_detail')}</p></div>}</section>
  </div>}
  {!chatOnly&&<Modal open={open} onClose={()=>setOpen(false)} title={t('new_message')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api('/conversations','POST',{...f,customer_id:portal?null:f.customer_id});toast.success(t('created'));setOpen(false);load();}catch(e){error(e);}finally{setBusy(false);}}}>{!portal&&<Field label={t('customer')}><select data-testid="conversation-customer" required value={f.customer_id} onChange={e=>setF({...f,customer_id:e.target.value})}><option value="">—</option>{customers.map(row=><option key={row.id} value={row.id}>{row.business_name}</option>)}</select></Field>}<Field label={t('subject')}><input data-testid="conversation-subject-input" required minLength={3} value={f.subject} onChange={e=>setF({...f,subject:e.target.value})}/></Field><Field label={t('message')}><textarea data-testid="conversation-body" required value={f.body} onChange={e=>setF({...f,body:e.target.value})}/></Field><FormActions busy={busy} onClose={()=>setOpen(false)}/></form></Modal>}
 </>;
}
