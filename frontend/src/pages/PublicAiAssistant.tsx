import React,{useEffect,useRef,useState} from 'react';
import {ArrowRight,BookOpen,BrainCircuit,LockKeyhole,Send,ShieldCheck} from 'lucide-react';
import {ApiError,api,streamApi} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {PublicLink as A} from '../public-links';
import {PublicSEO} from './PublicV2';
import '../public-ai.css';

export default function PublicAiAssistant(){
 const{language,t}=useApp();
 const[status,setStatus]=useState<any>(null),[question,setQuestion]=useState(''),[messages,setMessages]=useState<any[]>([]);
 const[busy,setBusy]=useState(false),[draft,setDraft]=useState(''),[failure,setFailure]=useState<any>(null);
 const abort=useRef<AbortController|null>(null),bottom=useRef<HTMLDivElement>(null);
 useResourceEffect(()=>{api('/ai/public/status').then(setStatus).catch(setFailure);},[]);
 useEffect(()=>{bottom.current?.scrollIntoView({behavior:'smooth',block:'end'});},[messages.length,draft]);
 const ask=async(e:React.FormEvent)=>{
  e.preventDefault();const q=question.trim();if(busy||!status?.enabled||q.length<3)return;
  const history=messages.slice(-6).map(message=>({role:message.role,content:message.role==='user'?message.body:message.answer?.answer||''})).filter(turn=>turn.content);
  setQuestion('');setFailure(null);setBusy(true);setDraft('');setMessages(rows=>[...rows,{id:crypto.randomUUID(),role:'user',body:q}]);
  abort.current=new AbortController();
  try{
   await streamApi('/ai/public/ask',{question:q,language,history},(type,data)=>{
    if(type==='delta')setDraft(value=>value+data.text);
    if(type==='done'){setMessages(rows=>[...rows,{id:crypto.randomUUID(),role:'assistant',answer:data.answer,sources:data.sources||[]}]);setDraft('');}
    if(type==='error')setFailure(new ApiError(data.message,data.code,502));
   },abort.current.signal);
  }catch(e:any){if(e.name!=='AbortError')setFailure(e);}
  finally{setBusy(false);setDraft('');abort.current=null;}
 };
 return <div className="v2-content-page public-ai-page"><PublicSEO/><span className="ref-eyebrow">RTEQ SOLUTIONS</span>
  <h1 data-testid="public-ai-title">{t('ai_public_title')}</h1><p className="library-description">{t('ai_public_subtitle')}</p>
  <div className="public-ai-shell"><div className="public-ai-heading"><span><BrainCircuit size={22}/></span><div><strong>RTEQ AI</strong><small><ShieldCheck size={13}/>{t('ai_public_guest')}</small></div></div>
   {!status?.enabled&&<div className="public-ai-unavailable" data-testid="public-ai-disabled"><LockKeyhole size={19}/><div><strong>{t('ai_public_disabled')}</strong><p>{t('ai_public_disabled_help')}</p></div></div>}
   {status?.mode==='knowledge_only'&&<p className="public-ai-contact-note" data-testid="public-ai-grounded-mode">{t('ai_grounded_mode_help')}</p>}
   <div className="public-ai-transcript" data-testid="public-ai-conversation" aria-live="polite">
    {!messages.length&&<div className="public-ai-welcome"><BookOpen size={31}/><p>{t('ai_public_empty')}</p><A to="/knowledge" className="orange-text-link" data-testid="public-ai-knowledge-link">{t('knowledge')}<ArrowRight size={15}/></A></div>}
    {messages.map(message=>message.role==='user'?<div className="public-ai-question" key={message.id}><span>{language==='el'?'Εσείς':'You'}</span><p>{message.body}</p></div>:<article className="public-ai-answer" key={message.id}><span><BrainCircuit size={15}/>RTEQ AI</span><p>{message.answer?.answer}</p>{message.answer?.steps?.length>0&&<ol>{message.answer.steps.map((step:string,i:number)=><li key={i}>{step}</li>)}</ol>}{message.answer?.missing_information?.length>0&&<p className="public-ai-missing">{message.answer.missing_information.join(' ')}</p>}{message.sources?.length>0&&<div className="public-ai-sources"><b>{t('ai_sources')}</b>{message.sources.map((source:any,i:number)=><A key={source.id} to={source.path||'/knowledge'} data-testid={`public-ai-source-${i}`}><BookOpen size={14}/>{source.title}<ArrowRight size={13}/></A>)}</div>}</article>)}
    {busy&&<article className="public-ai-answer public-ai-pending"><span><BrainCircuit size={15}/>RTEQ AI</span><p>{draft||t('ai_checking')}</p></article>}
    {failure&&<div className="public-ai-error" role="alert">{failure.message||t('ai_public_disabled_help')}</div>}<div ref={bottom}/>
   </div>
   <form className="public-ai-composer" onSubmit={ask}><textarea data-testid="public-ai-question" aria-label={t('ai_public_placeholder')} value={question} onChange={e=>setQuestion(e.target.value)} maxLength={2000} rows={3} placeholder={t('ai_public_placeholder')} disabled={busy||!status?.enabled}/><div><span>{question.length}/2000</span><button className="ref-button dark" data-testid="public-ai-submit" disabled={busy||!status?.enabled||question.trim().length<3}>{busy?t('ai_checking'):t('ai_ask')}<Send size={15}/></button></div></form>
  </div>
  <p className="public-ai-contact-note">{t(status?.mode==='knowledge_only'?'ai_public_privacy_grounded':'ai_public_privacy')}<br/>{t('ai_public_signin')} <A to="/login">{t('login')}</A> · <A to="/contact">{t('contact')}</A></p>
 </div>;
}
