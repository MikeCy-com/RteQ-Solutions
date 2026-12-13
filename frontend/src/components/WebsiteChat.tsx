import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowRight,History,Plus,ChevronDown,Headphones,ImagePlus,MessageCircle,Send,ShieldCheck,X} from 'lucide-react';
import {api,publicApi} from '../api';
import {supportedImageFile} from '../image-upload';
import {useApp} from '../context';
import {PublicLink} from '../public-links';
import {footerSafeChatBottom} from '../chat-footer-position';
import {chatGuides,guideCode} from '../chat-guides';
import AnswerRating from './AnswerRating';
import ChatTranscript from './ChatTranscript';
import './WebsiteChat.css';

type Turn={id:string;role:'user'|'assistant'|'agent';body:string;created_at?:string;mode?:string;links?:{title:string;path:string}[];agent_name?:string};
type Session={id:string;token?:string};
const labels={
 en:{header:'RTEQ Online Assistant',subtitle:'How can we help?',greeting:"Hi! Welcome to RTEQ Solutions. I'm your virtual assistant. How can I help you today?",name:'Your name',email:'Email address',phone:'Phone number (optional if email provided)',privacy:'I understand my contact details and conversation will be recorded so RTEQ can respond.',start:'Start conversation',type:'Write your message…',send:'Send message',close:'Close chat',open:'Chat with us',contact:'First, how can we reach you?',contactNote:'Please provide your name and an email or phone number before the conversation begins.',agent:'A live RTEQ agent will continue this conversation.',hours:'What are your business hours?',location:'Where is your store?',product:'I am looking for a product',key:'I need a car key quote',make:'Vehicle make',model:'Vehicle model',year:'Year',photo:'A clear photo of the key',notes:'Notes (optional)',quote:'Send request for quote',keyTitle:'Car key quotation',waiting:'Sending…',required:'A name and email or phone number are required.',imageError:'Please select a JPG, PNG or WebP image under 4 MB.',error:'Connection unavailable. Your message was not sent; please try again.',consent:'Please accept conversation recording to continue.',secured:'Your chat is recorded for customer support.',powered:'RTEQ Automotive Solutions',history:'Previous chats',newChat:'New conversation',back:'Back to chat',emptyHistory:'No previous conversations yet.',historyHeading:'Your conversations',openHistory:'View conversation',historyError:'Unable to load your chat history.'},
 el:{header:'Βοηθός RTEQ',subtitle:'Πώς μπορούμε να βοηθήσουμε;',greeting:'Γεια σας! Καλώς ήρθατε στη RTEQ Solutions. Είμαι ο ψηφιακός σας βοηθός. Πώς μπορώ να σας εξυπηρετήσω;',name:'Ονοματεπώνυμο',email:'Διεύθυνση email',phone:'Τηλέφωνο (προαιρετικό αν δώσετε email)',privacy:'Κατανοώ ότι τα στοιχεία επικοινωνίας και η συνομιλία καταγράφονται ώστε η RTEQ να απαντήσει.',start:'Έναρξη συνομιλίας',type:'Γράψτε το μήνυμά σας…',send:'Αποστολή μηνύματος',close:'Κλείσιμο συνομιλίας',open:'Μιλήστε μαζί μας',contact:'Πώς μπορούμε να επικοινωνήσουμε;',contactNote:'Συμπληρώστε όνομα και email ή τηλέφωνο πριν ξεκινήσουμε.',agent:'Εκπρόσωπος της RTEQ θα συνεχίσει τη συνομιλία.',hours:'Ποιο είναι το ωράριό σας;',location:'Πού βρίσκεται το κατάστημά σας;',product:'Ψάχνω ένα προϊόν',key:'Θέλω προσφορά για κλειδί αυτοκινήτου',make:'Μάρκα οχήματος',model:'Μοντέλο',year:'Έτος',photo:'Καθαρή φωτογραφία του κλειδιού',notes:'Σχόλια (προαιρετικά)',quote:'Αποστολή αιτήματος προσφοράς',keyTitle:'Προσφορά για κλειδί αυτοκινήτου',waiting:'Αποστολή…',required:'Απαιτείται όνομα και email ή τηλέφωνο.',imageError:'Επιλέξτε εικόνα JPG, PNG ή WebP έως 4 MB.',error:'Η σύνδεση δεν είναι διαθέσιμη. Το μήνυμα δεν στάλθηκε. Δοκιμάστε ξανά.',consent:'Αποδεχθείτε την καταγραφή συνομιλίας για να συνεχίσετε.',secured:'Η συνομιλία καταγράφεται για την εξυπηρέτησή σας.',powered:'RTEQ Automotive Solutions',history:'Προηγούμενες συνομιλίες',newChat:'Νέα συνομιλία',back:'Επιστροφή στη συνομιλία',emptyHistory:'Δεν υπάρχουν προηγούμενες συνομιλίες.',historyHeading:'Οι συνομιλίες σας',openHistory:'Προβολή συνομιλίας',historyError:'Δεν ήταν δυνατή η φόρτωση του ιστορικού.'}
};
async function fileToDataUrl(file:File):Promise<string>{
 return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>{
  let url=String(reader.result);
  if(!file.type){
   const ext=file.name.toLowerCase().split('.').pop();
   const mime=ext==='png'?'image/png':ext==='webp'?'image/webp':'image/jpeg';
   url=url.replace(/^data:[^;]*;/,`data:${mime};`);
  }
  resolve(url);
 };reader.onerror=()=>reject(new Error('FILE_READ_FAILED'));reader.readAsDataURL(file);});
}
export default function WebsiteChat({portalMode=false,inline=false}:{portalMode?:boolean;inline?:boolean}){
 const[guide,setGuide]=useState('');
 const guided=chatGuides[guide];
 const{language,user}=useApp();const lang=language==='el'?'el':'en';const l=labels[lang];
 const isAccount=Boolean(user?.id);
 const workshop=inline&&user?.account_type!=='individual'&&(user?.account_type!=='business'||user?.business_approval_state==='approved')
  &&user?.roles?.some((role:string)=>['customer','dealer'].includes(role));
 const customerFirstName=String(user?.name||'').trim().split(/\s+/)[0]||'';
 const[open,setOpen]=useState(inline),[config,setConfig]=useState<any>(null),[session,setSession]=useState<Session|null>(null),
 [messages,setMessages]=useState<Turn[]>([]),[draft,setDraft]=useState(''),[pendingQuestion,setPendingQuestion]=useState(''),[needsContact,setNeedsContact]=useState(false);
 const[archive,setArchive]=useState<any[]|null>(null),[archiveTurns,setArchiveTurns]=useState<any[]>([]);
 const loadArchive=async(id?:string)=>{
  setBusy(true);setHistoryError(false);setArchiveTurns([]);
  try{
   if(id){const detail=await api<any>('/ai/conversations/'+encodeURIComponent(id));setArchiveTurns(detail.messages||[]);}
   else setArchive(await api<any[]>('/ai/conversations'));
  }catch{setHistoryError(true);}finally{setBusy(false);}
 };
 const [earlier,setEarlier]=useState(false),[pastEarlier,setPastEarlier]=useState(false);
 const[historyOpen,setHistoryOpen]=useState(false),[pastChats,setPastChats]=useState<any[]>([]),
 [pastMessages,setPastMessages]=useState<Turn[]>([]),[selectedPast,setSelectedPast]=useState<string|null>(null),
 [historyError,setHistoryError]=useState(false);
 const[contact,setContact]=useState(()=>({name:String(user?.name||''),email:String(user?.email||''),phone:String(user?.phone||''),privacy_accepted:false}));
 const[quoteMode,setQuoteMode]=useState(false),[quote,setQuote]=useState({make:'',model:'',year:'',notes:''}),[photo,setPhoto]=useState<File|null>(null);
 const[busy,setBusy]=useState(false),[failure,setFailure]=useState('');const bottom=useRef<HTMLDivElement>(null),input=useRef<HTMLTextAreaElement>(null),launcher=useRef<HTMLButtonElement>(null);
 const[status,setStatus]=useState('bot'),[pendingAgent,setPendingAgent]=useState(false);
 const[resuming,setResuming]=useState(inline&&isAccount);
 const waiting=status==='waiting_agent',human=status==='human',closed=status==='closed';
 const requestLabel=guided?.agent||(lang==='el'?'Μιλήστε με εκπρόσωπο':'Talk to a live agent');
 const[footerBottom,setFooterBottom]=useState<number|null>(null);
 // The floating launcher is always visible, but moves above footer controls
 // (privacy, language, back-to-top) when visitors reach the end of a page.
 useEffect(()=>{
  if(portalMode||inline)return;
  let frame=0;
  const update=()=>{
   if(frame)return;
   frame=window.requestAnimationFrame(()=>{
    frame=0;
    const actions=document.querySelector<HTMLElement>('.v2-footer-bottom > div');
    if(!actions){setFooterBottom(null);return;}
    const rect=actions.getBoundingClientRect();
    const next=footerSafeChatBottom(window.innerHeight,rect.top,rect.bottom,window.innerWidth<=650?10:18);
    setFooterBottom(previous=>previous===next?previous:next);
   });
  };
  update();
  window.addEventListener('scroll',update,{passive:true});
  window.addEventListener('resize',update);
  const actions=document.querySelector<HTMLElement>('.v2-footer-bottom > div');
  const observer=typeof ResizeObserver!=='undefined'&&actions?new ResizeObserver(update):null;
  if(observer&&actions)observer.observe(actions);
  return()=>{window.removeEventListener('scroll',update);window.removeEventListener('resize',update);observer?.disconnect();if(frame)window.cancelAnimationFrame(frame);};
 },[portalMode,language,inline]);

 // Guest chat state is memory-only. A hard refresh/return creates a fresh guest
 // conversation, and historic browser tokens are deliberately discarded.
 useEffect(()=>{
  try{sessionStorage.removeItem('rteq-website-chat-session');sessionStorage.removeItem('rteq-portal-website-chat-session');}catch{}
  setGuide('');setSession(null);setMessages([]);setStatus('bot');setPendingAgent(false);setPendingQuestion('');setHistoryOpen(false);setSelectedPast(null);
  setArchive(null);setArchiveTurns([]);setPastMessages([]);setPastChats([]);setNeedsContact(false);setDraft('');
  setContact({name:String(user?.name||''),email:String(user?.email||''),phone:String(user?.phone||''),privacy_accepted:false});
 },[user?.id,user?.name,user?.email,user?.phone]);
 useEffect(()=>{
  if(!isAccount||!open)return;
  let active=true;setHistoryError(false);
  api<{conversations:any[]}>('/account/website-chats').then(async r=>{
   if(!active)return;
   const chats=r.conversations||[];setPastChats(chats);
   const latest=chats.find(c=>['bot','waiting_agent','human'].includes(c.status));
   if(inline&&latest){
    const detail=await api<any>('/account/website-chats/'+encodeURIComponent(latest.id));
    if(active&&detail.chat?.status!=='closed'){
     setGuide(guideCode(detail.chat?.guide_language));setEarlier(Boolean(detail.has_earlier));setMessages(detail.messages||[]);setStatus(detail.chat?.status||'bot');setSession({id:latest.id});
    }
   }
  }).catch(()=>{if(active)setHistoryError(true);}).finally(()=>{if(active)setResuming(false);});
  return()=>{active=false;};
 },[isAccount,open,user?.id,inline]);
 const newConversation=()=>{
  setHistoryOpen(false);setSelectedPast(null);setPastMessages([]);setStatus('bot');setPendingAgent(false);setQuote({make:'',model:'',year:'',notes:''});setPhoto(null);
  setSession(null);setMessages([]);setNeedsContact(false);setPendingQuestion('');
  setQuoteMode(false);setFailure('');setDraft('');setContact(old=>({...old,privacy_accepted:false}));
 };
 const viewConversation=async(id:string)=>{
  if(busy)return;setBusy(true);setSelectedPast(id);setPastMessages([]);setHistoryError(false);
  try{const r=await api<{messages:Turn[];has_earlier?:boolean;chat?:{status:string;guide_language?:string}}>(`/account/website-chats/${encodeURIComponent(id)}`);
   setPastEarlier(Boolean(r.has_earlier));setPastMessages(r.messages||[]);
   if(r.chat&&r.chat.status!=='closed'){
    setGuide(guideCode(r.chat.guide_language));setSession({id});setEarlier(Boolean(r.has_earlier));setStatus(r.chat.status);setMessages(r.messages||[]);setHistoryOpen(false);setQuoteMode(false);setNeedsContact(false);setDraft('');setPendingQuestion('');setPendingAgent(false);
   }
  }catch{setHistoryError(true);}finally{setBusy(false);}
 };
 useEffect(()=>{let active=true;Promise.resolve().then(()=>publicApi('/public/chat/config?language='+lang)).then(c=>{if(active)setConfig(c);}).catch(()=>{if(active)setConfig({enabled:true});});return()=>{active=false;};},[lang]);
 useEffect(()=>{
  if(!session||!open||historyOpen||busy||closed)return;
  let alive=true,loading=false;
  const refresh=()=>{if(loading||document.hidden)return;loading=true;return (
   isAccount?api<any>(`/account/website-chats/${encodeURIComponent(session.id)}`)
    :publicApi<any>('/public/chat/'+session.id+'/history','POST',{token:session.token})
  ).then(r=>{if(alive){setEarlier(Boolean(r.has_earlier));setMessages(r.messages||[]);setStatus(r.chat?.status||'bot');}}).catch((err:any)=>{
   if(alive&&err.status===404){setSession(null);setMessages([]);}
  }).finally(()=>{loading=false;});};
  void refresh();
  const interval=window.setInterval(refresh,9000);
  return()=>{alive=false;window.clearInterval(interval);};
 },[session,open,historyOpen,isAccount,busy,closed]);
 const formatTime=useMemo(()=>new Intl.DateTimeFormat(lang==='el'?'el-GR':'en-GB',{
  day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'
 }),[lang]);
 const [readingEarlier,setReadingEarlier]=useState(false);
 const followLatest=()=>{
  const body=bottom.current?.parentElement;
  if(body)body.scrollTop=body.scrollHeight;
  setReadingEarlier(false);
 };
 const lastTurn=messages[messages.length-1]?.id;
 useEffect(()=>setReadingEarlier(false),[session?.id,historyOpen]);
 useEffect(()=>{
  if(!open||historyOpen||!bottom.current)return;
  const body=bottom.current.parentElement;
  if(inline&&body){
   if(!readingEarlier)body.scrollTop=body.scrollHeight;
  }
  else bottom.current.scrollIntoView?.({behavior:'smooth',block:'nearest'});
 },[lastTurn,open,needsContact,quoteMode,historyOpen,inline,readingEarlier]);
 useEffect(()=>{if(!open||inline)return;const onKey=(event:KeyboardEvent)=>{if(event.key==='Escape'){setOpen(false);launcher.current?.focus();}};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey);},[open,inline]);
 const startChat=async(e:React.FormEvent)=>{e.preventDefault();if(busy)return;setFailure('');
  if(!contact.name.trim()||!(contact.email.trim()||contact.phone.replace(/\D/g,'').length>=7)){setFailure(l.required);return;}
  if(!contact.privacy_accepted){setFailure(l.consent);return;}
  setBusy(true);
  try{
   const r=isAccount?await api<any>('/account/website-chats','POST',{language:lang,privacy_accepted:contact.privacy_accepted})
    :await publicApi<any>('/public/chat/start','POST',{...contact,language:lang});
   const next:Session={id:r.chat.id,token:r.token};
   setSession(next);setEarlier(false);setMessages(r.messages||[]);setNeedsContact(false);
   if(isAccount)setPastChats(old=>[r.chat,...old]);
   if(pendingQuestion){
    const q=pendingQuestion;setPendingQuestion('');
    const response=isAccount?await api<any>(`/account/website-chats/${encodeURIComponent(next.id)}/messages`,'POST',{text:q,language:lang,...(guide?{guide_language:guide}:{}),request_agent:pendingAgent})
     :await publicApi<any>('/public/chat/'+next.id+'/messages','POST',{token:next.token,text:q,language:lang,...(guide?{guide_language:guide}:{}),request_agent:pendingAgent});
    setMessages(old=>[...old,...(response.messages||[])]);setStatus(response.chat.status);setDraft('');setPendingAgent(false);
    if(response.key_quote_requested)setQuoteMode(true);
   }
  }
  catch(e:any){setPendingAgent(false);setFailure(e.message||l.error);}finally{setBusy(false);}
 };
 const sendQuestion=async(text:string,agent=false,current:Session|null=session,preserveDraft=false)=>{const q=text.trim();if(!q||busy)return;setFailure('');
  if(!current){setPendingAgent(agent);setPendingQuestion(q);setNeedsContact(true);return;}
  setBusy(true);try{const response=isAccount?await api<any>(`/account/website-chats/${encodeURIComponent(current.id)}/messages`,'POST',{text:q,language:lang,...(guide?{guide_language:guide}:{}),request_agent:agent})
   :await publicApi<any>('/public/chat/'+current.id+'/messages','POST',{token:current.token,text:q,language:lang,...(guide?{guide_language:guide}:{}),request_agent:agent});
    setReadingEarlier(false);
    setMessages(old=>{const ids=new Set(old.map(m=>m.id));return [...old,...(response.messages||[]).filter((m:Turn)=>!ids.has(m.id))];});
    if(!preserveDraft)setDraft('');
    setStatus(response.chat.status);setQuoteMode(false);setPendingAgent(false);if(response.key_quote_requested)setQuoteMode(true);
  }catch(e:any){setFailure(e.message||l.error);}finally{setBusy(false);}
 };
 const send=(e:React.FormEvent)=>{e.preventDefault();void sendQuestion(draft);};
 const sendQuote=async(e:React.FormEvent)=>{e.preventDefault();if(!session||!photo||busy){setFailure(l.imageError);return;}
  if(!supportedImageFile(photo,4*1024*1024)){setFailure(l.imageError);return;}
  setBusy(true);setFailure('');try{const image=await fileToDataUrl(photo);
   const payload={make:quote.make,model:quote.model,year:Number(quote.year),notes:quote.notes,key_photo_data_url:image};
   const result=isAccount?await api<any>(`/account/website-chats/${encodeURIComponent(session.id)}/key-quote`,'POST',payload)
    :await publicApi<any>('/public/chat/'+session.id+'/key-quote','POST',{token:session.token,...payload});
   if(result.message)setMessages(old=>[...old,result.message]);setQuoteMode(false);setQuote({make:'',model:'',year:'',notes:''});setPhoto(null);
  }catch(e:any){setFailure(e.message||l.error);}finally{setBusy(false);}
 };
 if(config?.enabled===false&&!session)return inline?<p role="status">{lang==='el'?'Η συνομιλία δεν είναι διαθέσιμη.':'Chat is currently unavailable. Please contact the team through your existing messages.'}</p>:null;
 if(resuming)return <p role="status">{lang==='el'?'Φόρτωση…':'Loading conversations…'}</p>;
 const identity=(msg:Turn)=>{
  if(!inline)return null;
  const speaker=msg.role==='user'?(lang==='el'?'Εσείς':'You'):
   msg.role==='agent'?(msg.agent_name||'RTEQ team'):(lang==='el'?'Βοηθός AI':'AI Assistant');
  const date=msg.created_at?new Date(msg.created_at):null;
  return <div className="portal-chat-byline"><strong>{speaker}</strong>
   {date&&Number.isFinite(date.getTime())&&<time dateTime={msg.created_at}>{formatTime.format(date)}</time>}
  </div>;
 };
 const suggestedCount=Number(config?.suggestions?.length||0);const choices=suggestedCount>=3&&suggestedCount<=4?config.suggestions:[l.hours,l.location,l.product,l.key];
 return <div className={'rteq-website-chat'+(inline?' rteq-chat-inline':portalMode?' rteq-portal-chat':'')} style={!portalMode&&!open&&footerBottom!==null?{bottom:footerBottom}:undefined} data-testid={portalMode?'rteq-portal-chat':'rteq-website-chat'}>
  {!open&&<button ref={launcher} type="button" className="rteq-chat-launcher" data-testid={portalMode?'portal-chat-open':'chat-open'} onClick={()=>setOpen(true)} aria-label={l.open}><MessageCircle size={portalMode?19:23}/><span>{portalMode?(lang==='el'?'Μπορείτε να με ρωτήσετε ό,τι θέλετε, οποιαδήποτε στιγμή'+(customerFirstName?', '+customerFirstName:'')+'!':'You can ask me anything, anytime'+(customerFirstName?', '+customerFirstName:'')+'!'):(lang==='el'?'Βοήθεια':'Chat with us')}</span></button>}
  {open&&<section role={inline?'region':'dialog'} aria-modal={inline?undefined:false} aria-label={l.header} className="rteq-chat-panel" data-testid="chat-panel">
   {!inline&&<header className="rteq-chat-header"><div className="rteq-chat-avatar"><img src="/brand/rteq-chat-icon.svg" alt="RTEQ"/></div><div><strong>{l.header}</strong><small><span className="rteq-chat-status"/>{l.subtitle}</small></div>{!inline&&<button type="button" onClick={()=>{setOpen(false);launcher.current?.focus();}} aria-label={l.close}><X size={20}/></button>}</header>}
   {isAccount&&<div className="rteq-chat-toolbar">
     {inline&&<div className="portal-chat-brand"><img src="/brand/rteq-chat-icon.svg" alt=""/><strong>{l.header}</strong></div>}
     <button type="button" disabled={busy} data-testid="chat-show-history" aria-pressed={historyOpen}
      onClick={()=>{setHistoryOpen(!historyOpen);setSelectedPast(null);setPastMessages([]);}}>
      {inline&&<History size={16}/>}{l.history}{pastChats.length>0&&<span>{pastChats.length}</span>}
     </button>
     <button type="button" disabled={busy} data-testid="chat-new-conversation" onClick={newConversation}>
      {inline&&<Plus size={16}/>}{l.newChat}
     </button>
   </div>}
   {!historyOpen&&<div className="rteq-agent-action">
    {workshop&&<details className="portal-chat-help">
     <summary data-testid="portal-chat-guide">{lang==='el'?'Οδηγός πύλης':'Portal guide'}</summary>
     <div>
      <PublicLink to="/portal/tools">{lang==='el'?'Συσκευές και άδειες':'Devices & licences'} <ArrowRight size={14}/></PublicLink>
      <PublicLink to="/portal/support">{lang==='el'?'Αιτήματα υποστήριξης':'Support requests'} <ArrowRight size={14}/></PublicLink>
      <PublicLink to="/portal/files">{lang==='el'?'Υπηρεσίες αρχείων':'File service'} <ArrowRight size={14}/></PublicLink>
     </div>
    </details>}
    <div role="status">
    {waiting?guided?.waiting||(lang==='el'?'Σε αναμονή εκπροσώπου. Θα απαντήσουμε εδώ.':'Waiting for an agent. The team will reply here.'):
     human?guided?.joined||(lang==='el'?'Η ομάδα RTEQ είναι στη συνομιλία.':'You’re chatting with the RTEQ team.'):
     closed?(lang==='el'?'Η συνομιλία έκλεισε.':'This conversation is closed.'):
     <button type="button" data-testid="request-live-agent" disabled={busy||pendingAgent} onClick={()=>{setQuoteMode(false);void sendQuestion(draft.trim().length>1?draft:requestLabel,true);}}><Headphones size={16}/>{requestLabel}</button>}
    </div>
   </div>}
   {isAccount&&historyOpen?<div className="rteq-chat-history" data-testid="chat-history-panel">
    <button type="button" className="rteq-chat-history-back" onClick={()=>{setHistoryOpen(false);setSelectedPast(null);}}>{l.back}</button>
    <strong>{l.historyHeading}</strong>
    {historyError&&<p role="alert">{l.historyError}</p>}
    {!pastChats.length&&!historyError&&<p>{l.emptyHistory}</p>}
    <div className="rteq-chat-history-list">
     {pastChats.map(item=><button type="button" className={selectedPast===item.id?'active':''} data-testid={`chat-history-item-${item.id}`} key={item.id}
      onClick={()=>void viewConversation(item.id)}>
       <span>{item.subject&&item.subject!=='Website chat'?item.subject:(language==='el'?'Συνομιλία RTEQ':'RTEQ conversation')}</span>
       <small>{item.created_at?new Date(item.created_at).toLocaleDateString(language==='el'?'el-GR':'en-GB'):''}</small>
      </button>)}
    </div>
    {portalMode&&user?.permissions?.includes('ai.use')&&<details onToggle={event=>{if(event.currentTarget.open&&!archive&&!busy)void loadArchive();}}>
     <summary>{lang==='el'?'Παλαιότερες συνομιλίες AI (μόνο ανάγνωση)':'Earlier AI conversations (read only)'}</summary>
     <div className="rteq-chat-history-list">
      {archive?.length===0&&<p>{l.emptyHistory}</p>}
      {archive?.map(item=><button type="button" disabled={busy} key={item.id} onClick={()=>void loadArchive(item.id)}>{item.title||new Date(item.created_at).toLocaleDateString()}</button>)}
     </div>
     {archiveTurns.map(turn=><div key={turn.id} className={'rteq-chat-message '+(turn.role==='user'?'visitor':'assistant')}>{turn.status==='stale'?(lang==='el'?'Η απάντηση δεν είναι πλέον διαθέσιμη.':'This answer is no longer current.'):turn.answer?.answer||turn.body}</div>)}
    </details>}
    {selectedPast&&<div className="rteq-chat-history-messages" data-testid="chat-history-messages">
     <ChatTranscript key={selectedPast} chatId={selectedPast} language={lang} audience="account" messages={pastMessages} hasEarlier={pastEarlier} renderTurn={(msg:Turn)=><div className={'rteq-chat-message '+(msg.role==='user'?'visitor':'assistant')} key={msg.id}>{identity(msg)}<div>{msg.body}</div></div>}/>
    </div>}
   </div>:<><div className="rteq-chat-body" aria-live="polite" onScroll={inline?event=>{
     const body=event.currentTarget;
     setReadingEarlier(body.scrollHeight-body.scrollTop-body.clientHeight>72);
    }:undefined}>{!inline&&<div className="rteq-chat-day">RTEQ SOLUTIONS</div>}
   {messages.length===0&&<div className="rteq-chat-message assistant">{config?.greeting||l.greeting}</div>}
   {session&&<ChatTranscript key={session.id} chatId={session.id} language={lang} audience={isAccount?'account':'guest'} token={session.token} messages={messages} hasEarlier={earlier} renderTurn={(msg:Turn)=><div className={'rteq-chat-message '+(msg.role==='user'?'visitor':'assistant')} key={msg.id} data-testid={'chat-turn-'+msg.role}>{identity(msg)}<div>{msg.body}</div>{(msg.links||[]).map(link=><PublicLink key={link.path} className="rteq-chat-link" to={link.path} onClick={()=>{if(!inline)setOpen(false);}}>{link.title}<ArrowRight size={14}/></PublicLink>)}{!inline&&msg.role==='agent'&&<small>{msg.agent_name||'RTEQ team'}</small>}{isAccount&&<AnswerRating chatId={session.id} turn={msg} el={lang==='el'} handoff={!waiting&&!human&&!closed&&!busy?()=>void sendQuestion(requestLabel,true,session,true):undefined}/>}</div>}/>}
   {config?.guides_enabled&&!needsContact&&!waiting&&!human&&!closed&&<label className="rteq-chat-guide">
    {language==='el'?'Γλώσσα οδηγού':'Help language'}
    <select value={guide} disabled={busy} onChange={event=>setGuide(event.target.value)} aria-label="Help language">
     <option value="">{language==='el'?'Ελληνικά':'English'}</option>
     {Object.entries(chatGuides).map(([code,item])=><option key={code} value={code}>{item.name}</option>)}
    </select>
   </label>}
   {(!session||guide)&&!needsContact&&!waiting&&!human&&!closed&&<div className="rteq-chat-suggestions">{(guided?.choices||choices).map((choice:string,i:number)=><button type="button" key={choice} onClick={()=>void sendQuestion(choice)} data-testid={'chat-suggestion-'+i}>{choice}<ArrowRight size={13}/></button>)}</div>}
   {needsContact&&!session&&<form className="rteq-chat-form" onSubmit={startChat}><h3>{pendingAgent?requestLabel:l.contact}</h3><button type="button" className="rteq-chat-history-back" disabled={busy} onClick={()=>{setNeedsContact(false);setPendingAgent(false);setPendingQuestion('');}}>{l.back}</button><p>{l.contactNote}</p><input required maxLength={120} placeholder={l.name} aria-label={l.name} value={contact.name} onChange={e=>setContact({...contact,name:e.target.value})}/><input type="email" placeholder={l.email} aria-label={l.email} value={contact.email} onChange={e=>setContact({...contact,email:e.target.value})}/><input type="tel" maxLength={35} placeholder={l.phone} aria-label={l.phone} value={contact.phone} onChange={e=>setContact({...contact,phone:e.target.value})}/><label className="rteq-chat-consent"><input type="checkbox" checked={contact.privacy_accepted} onChange={e=>setContact({...contact,privacy_accepted:e.target.checked})}/><span>{l.privacy}</span></label><button className="rteq-chat-submit" disabled={busy} type="submit">{busy?l.waiting:l.start}<ArrowRight size={15}/></button></form>}
   {quoteMode&&session&&!human&&!waiting&&!closed&&<form className="rteq-chat-form" onSubmit={sendQuote}><h3>{l.keyTitle}</h3><input required maxLength={80} placeholder={l.make} aria-label={l.make} value={quote.make} onChange={e=>setQuote({...quote,make:e.target.value})}/><input required maxLength={100} placeholder={l.model} aria-label={l.model} value={quote.model} onChange={e=>setQuote({...quote,model:e.target.value})}/><input required type="number" min="1950" max="2100" placeholder={l.year} aria-label={l.year} value={quote.year} onChange={e=>setQuote({...quote,year:e.target.value})}/><label className="rteq-chat-upload"><ImagePlus size={16}/>{l.photo}<input required type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>setPhoto(e.target.files?.[0]||null)}/></label><textarea maxLength={1000} rows={2} placeholder={l.notes} aria-label={l.notes} value={quote.notes} onChange={e=>setQuote({...quote,notes:e.target.value})}/><button className="rteq-chat-submit" disabled={busy} type="submit">{busy?l.waiting:l.quote}<ArrowRight size={15}/></button></form>}
   {inline&&busy&&<div className="portal-chat-busy" role="status">{lang==='el'?'Παρακαλώ περιμένετε…':'Please wait…'}</div>}
   {failure&&<p className="rteq-chat-error" role="alert">{failure}</p>}<div ref={bottom}/></div>
   {inline&&readingEarlier&&<button type="button" className="portal-chat-latest" onClick={followLatest}>
    <ChevronDown size={16}/>{lang==='el'?'Τελευταία μηνύματα':'Jump to latest'}
   </button>}
   {!closed&&!needsContact&&<form className="rteq-chat-composer" onSubmit={send}><textarea ref={input} aria-label={l.type} maxLength={2000} rows={inline?1:2} placeholder={l.type} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&draft.trim().length>=2){e.preventDefault();void sendQuestion(draft);}}}/><button type="submit" disabled={busy||draft.trim().length<2} aria-label={l.send}><Send size={19}/></button></form>}
   </>}
   <footer className="rteq-chat-footer"><ShieldCheck size={13}/><span>{l.secured}</span></footer>
  </section>}
 </div>;
}
