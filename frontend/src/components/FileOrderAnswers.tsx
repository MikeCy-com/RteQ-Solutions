import React from 'react';
import {fileOrderAnswerGroups} from '../file-service-answers';

type Props={items:any[];answers:Record<string,unknown>;local:(value:any)=>string;title:string;yes:string;no:string};

export default function FileOrderAnswers({items,answers,local,title,yes,no}:Props){
 const groups=fileOrderAnswerGroups(items,answers,local,{yes,no});
 if(!groups.length)return null;
 return <section className="file-order-answers" data-testid="file-order-answers">
  <h3>{title}</h3>
  {groups.map((group:any)=><div className="file-order-answer-group" key={group.id}>
   {groups.length>1&&<strong>{group.name}</strong>}
   <dl>{group.answers.map((answer:any)=><div key={answer.key}><dt>{answer.label}</dt><dd>{answer.value}</dd></div>)}</dl>
  </div>)}
 </section>;
}
