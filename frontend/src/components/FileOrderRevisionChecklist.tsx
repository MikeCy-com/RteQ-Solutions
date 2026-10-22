import React from 'react';
import {DateText} from './Elements';

export default function FileOrderRevisionChecklist({item,language}:{item:any;language:string}){
 const request=[...(item.quality_review_history||[])].reverse().find((entry:any)=>entry.action==='request_revision');
 if(!request)return null;
 const greek=language==='el';
 return <section className="file-order-revision-checklist" data-testid={`revision-checklist-${item.id}`}>
  <div className="file-order-revision-heading"><strong>{greek?'Αναθεώρηση':'Revision'} {request.revision_number||1}</strong><DateText value={request.reviewed_at}/></div>
  <p>{request.reason}</p>
  {!!request.checklist?.length&&<ul>{request.checklist.map((entry:string,index:number)=><li key={`${index}-${entry}`}>{entry}</li>)}</ul>}
  {request.billing_status==='no_additional_charge'&&<small>{greek?'Δεν προστίθεται επιπλέον χρέωση διακριτικών για αυτή την αναθεώρηση.':'No additional token charge for this revision.'}</small>}
 </section>;
}
