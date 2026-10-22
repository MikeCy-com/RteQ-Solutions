import React,{useState} from 'react';
import {MessageSquare,Send} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,DateText,Field} from './Elements';

type Props={orderId:string;language:string;canMessage:boolean;canRequest:boolean;canInternal?:boolean};

export default function FileOrderConversation({orderId,language,canMessage,canRequest,canInternal=false}:Props){
 const{error}=useApp();
 const[data,setData]=useState<any>({messages:[],action_required:0});
 const[body,setBody]=useState(''),[request,setRequest]=useState(false),[internal,setInternal]=useState(false),[replyTo,setReplyTo]=useState(''),[busy,setBusy]=useState(false);
 const greek=language==='el';
 const load=()=>api(`/file-orders/${encodeURIComponent(orderId)}/messages`).then(setData).catch(error);
 useResourceEffect(()=>{load();},[orderId]);
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);
  try{
   const kind=replyTo?'reply':internal?'internal_note':request?'information_request':'message';
   await api(`/file-orders/${encodeURIComponent(orderId)}/messages`,'POST',{body,kind,reply_to_id:replyTo||null});
   setBody('');setReplyTo('');setRequest(false);setInternal(false);await load();toast.success(greek?'Το μήνυμα αποθηκεύτηκε.':'Message sent.');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const replyToQuestion=(message:any)=>{setReplyTo(message.id);setRequest(false);setInternal(false);document.getElementById('file-order-message-body')?.focus();};
 return <section className="detail-section file-order-conversation" data-testid="file-order-conversation">
  <h2><MessageSquare size={17}/>{greek?'Ερωτήσεις και ενημερώσεις':'Questions and updates'}{data.action_required>0&&<span className="file-order-action-count">{data.action_required} {greek?'εκκρεμεί':'awaiting reply'}</span>}</h2>
  <div className="conversation-messages" data-testid="file-order-message-list">
   {data.messages.map((message:any)=><article key={message.id} className={`message-bubble ${message.kind==='internal_note'?'internal':''}`} data-testid={`file-order-message-${message.id}`}>
    <div><strong>{message.author_name}</strong><small>{message.kind==='information_request'?(greek?'Ζητήθηκαν πληροφορίες':'Information requested'):message.kind==='internal_note'?(greek?'Εσωτερική σημείωση':'Internal note'):message.kind==='reply'?(greek?'Απάντηση πελάτη':'Customer reply'):(greek?'Μήνυμα':'Message')}{message.answered===true?` · ${greek?'Απαντήθηκε':'Answered'}`:''}</small></div>
    <p>{message.body}</p><DateText value={message.created_at}/>
    {message.kind==='information_request'&&!message.answered&&canMessage&&!canRequest&&<Button variant="secondary small" data-testid={`answer-file-order-request-${message.id}`} onClick={()=>replyToQuestion(message)}>{greek?'Απάντηση':'Reply'}</Button>}
   </article>)}
   {!data.messages.length&&<p className="muted">{greek?'Δεν υπάρχουν ακόμη μηνύματα για αυτή την παραγγελία.':'No questions or updates yet.'}</p>}
  </div>
  {canMessage?<form className="message-composer" onSubmit={submit}>
   {replyTo&&<div className="file-order-replying">{greek?'Απαντάτε σε αίτημα πληροφοριών.':'Replying to an information request.'}<Button type="button" variant="secondary small" onClick={()=>setReplyTo('')}>{greek?'Ακύρωση':'Cancel'}</Button></div>}
   {!replyTo&&canRequest&&<div className="file-order-message-options">
    <label className="checkbox-label"><input type="checkbox" data-testid="file-order-request-toggle" checked={request} disabled={internal} onChange={e=>setRequest(e.target.checked)}/>{greek?'Ζητήστε πληροφορίες από τον πελάτη':'Request information from customer'}</label>
    {canInternal&&<label className="checkbox-label"><input type="checkbox" data-testid="file-order-internal-toggle" checked={internal} disabled={request} onChange={e=>setInternal(e.target.checked)}/>{greek?'Εσωτερική σημείωση':'Internal note'}</label>}
   </div>}
   <Field label={greek?'Μήνυμα':'Message'}><textarea id="file-order-message-body" data-testid="file-order-message-body" required minLength={2} maxLength={5000} value={body} onChange={e=>setBody(e.target.value)}/></Field>
   <Button disabled={busy||!body.trim()} data-testid="file-order-message-send"><Send size={15}/>{greek?'Αποστολή':'Send'}</Button>
  </form>:<p className="muted">{greek?'Έχετε πρόσβαση μόνο για ανάγνωση σε αυτά τα μηνύματα.':'You have read-only access to this thread.'}</p>}
 </section>;
}
