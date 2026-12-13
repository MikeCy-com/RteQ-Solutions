import React,{useEffect,useState} from 'react';
import {api,publicApi} from '../api';

type Props={chatId:string;audience:'account'|'guest'|'staff';token?:string;language:string;
 messages:any[];hasEarlier?:boolean;renderTurn:(message:any)=>React.ReactNode};

// Mount with the chat ID as key. Keep already loaded turns as the latest page advances.
export default function ChatTranscript({chatId,audience,token,language,messages,hasEarlier,renderTurn}:Props){
 const [saved,setSaved]=useState<any[]>([]);
 const [end,setEnd]=useState(false),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 const el=language==='el';
 const merge=(a:any[],b:any[])=>Array.from(new Map([...a,...b].map(m=>[m.id,m])).values());
 useEffect(()=>{
  if(!messages.length)return;
  setSaved(old=>old.length&&messages.some(m=>m.id===old[old.length-1].id)?merge(old,messages):messages);
 },[messages]);
 const turns=saved.length&&messages.some(m=>m.id===saved[saved.length-1].id)?merge(saved,messages):messages;
 const earlier=async()=>{
  if(busy||!turns.length)return;
  setBusy(true);setFailed(false);
  try{
   const suffix='?before='+encodeURIComponent(turns[0].id);
   const id=encodeURIComponent(chatId);
   const page=audience==='guest'?await publicApi<any>('/public/chat/'+id+'/history'+suffix,'POST',{token}):
    await api<any>('/'+audience+'/website-chats/'+id+suffix);
   setSaved(old=>merge(page.messages,old));
   setEnd(!page.has_earlier);
  }catch{setFailed(true);}finally{setBusy(false);}
 };
 return <>
  {!end&&(hasEarlier??messages.length>=180)&&turns.length>0&&<button type="button" disabled={busy}
   data-testid="earlier-chat-turns" className="rteq-chat-history-back" onClick={()=>void earlier()}>
   {failed?(el?'Αποτυχία φόρτωσης. Επανάληψη':'Could not load messages. Retry'):(el?'Παλαιότερα μηνύματα':'Load earlier messages')}
  </button>}
  {turns.map(renderTurn)}
 </>;
}
