import React from 'react';
import {Badge} from './Elements';
import {useApp} from '../context';

type Props={history:any[];t:(key:string)=>string;showInternal?:boolean};

export default function FileOrderTimeline({history,t,showInternal=false}:Props){
 const{language}=useApp();
 const events=history||[];
 if(!events.length)return null;
 return <section className="file-order-timeline" data-testid="file-order-timeline">
  <h3>{t('order_timeline')}</h3>
  <ol>{events.map((entry:any,index:number)=>{
   const message=showInternal?entry.reason:entry.customer_message;
   return <li key={entry.id||`${entry.occurred_at||index}-${entry.to_status}`}>
    <div className="file-order-timeline-heading">
     <strong>{entry.from_status?t('status.'+entry.from_status):t('order_created')}</strong>
     <Badge value={entry.to_status}/>
    </div>
    <small>{showInternal&&entry.actor_name?`${entry.actor_name} · `:''}<time dateTime={entry.occurred_at}>{entry.occurred_at?new Date(entry.occurred_at).toLocaleString(language==='el'?'el-GR':'en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'—'}</time></small>
    {message&&<p>{message}</p>}
    {entry.customer_message&&showInternal&&entry.customer_message!==message&&<p>{entry.customer_message}</p>}
   </li>;
  })}</ol>
 </section>;
}
