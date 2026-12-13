import React,{useEffect,useState} from 'react';
import {api} from '../api';
import './answer-rating.css';

export default function AnswerRating({chatId,turn,el,staff=false,handoff}:{
 chatId:string;turn:any;el:boolean;staff?:boolean;handoff?:()=>void;
}){
 const field=staff?'accuracy':'feedback';
 const [score,setScore]=useState(turn[field]),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 useEffect(()=>setScore(turn[field]),[turn,field]);
 if(staff&&turn.escalation==='unanswered')return <small>{el?'Κενό γνώσης':'Knowledge gap'}</small>;
 const answer=turn.role==='assistant'&&['guided','knowledge'].includes(turn.mode);
 if(!answer&&(staff||turn.role!=='agent'||turn.mode!=='human'))return null;
 const rate=async(value:string)=>{
  setBusy(true);setFailed(false);
  try{
   const url=(staff?'/staff':'/account')+'/website-chats/'+encodeURIComponent(chatId)+'/messages/'+encodeURIComponent(turn.id)+'/'+field;
   const result=await api(url,'PUT',{value});setScore(result.value);
  }catch{setFailed(true);}finally{setBusy(false);}
 };
 const yes=staff?'correct':'helpful',no=staff?'incorrect':'unhelpful';
 const question=staff?(el?'Σωστή απάντηση AI;':'Accurate AI answer?'):(el?'Ήταν χρήσιμο;':'Was this helpful?');
 return <div className="answer-rating" role="group" aria-label={question}>
  <span>{question}</span>
  <button type="button" disabled={busy} aria-pressed={score===yes} onClick={()=>void rate(yes)}>{el?'Ναι':'Yes'}</button>
  <button type="button" disabled={busy} aria-pressed={score===no} onClick={()=>void rate(no)}>{el?'Όχι':'No'}</button>
  {failed&&<span role="alert">{el?'Δοκιμάστε ξανά':'Could not save. Try again.'}</span>}
  {staff&&turn.feedback&&<small>{el?'Πελάτης':'Customer'} · {turn.feedback==='helpful'?(el?'Χρήσιμο':'Helpful'):(el?'Δεν βοήθησε':'Unhelpful')}</small>}
  {score===no&&handoff&&<button type="button" onClick={handoff}>{el?'Μιλήστε με εκπρόσωπο':'Talk to a live agent'}</button>}
 </div>;
}
