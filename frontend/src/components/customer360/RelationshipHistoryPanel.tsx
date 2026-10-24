import React,{useState} from 'react';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {DateText} from '../Elements';
import {InlineError} from '../InlineError';
import {cLabel} from '../../customer360-labels';

type RelationshipChange={id:string;previous_org_name:string;owner_org_name:string;actor_name:string;reason:string;created_at:string};

export const RelationshipHistoryPanel=({cid,version}:{cid:string;version:number})=>{
 const{language}=useApp();const L=(key:string)=>cLabel(key,language);
 const[rows,setRows]=useState<RelationshipChange[]>([]),[failure,setFailure]=useState<any>(null);
 useResourceEffect(()=>{setFailure(null);api(`/customers/${cid}/360/relationship-history`).then(setRows).catch(setFailure);},[cid,version]);
 return <section data-testid="c360-relationship-history"><h3>{L('relationship_history')}</h3><InlineError id="c360-relationship-history-error" error={failure}/>
  {rows.length?<div className="c360-record-list">{rows.map(row=><article className="c360-record" data-testid={`c360-relationship-change-${row.id}`} key={row.id}>
   <div className="c360-record-title"><strong>{row.previous_org_name||'—'} → {row.owner_org_name||'—'}</strong><DateText value={row.created_at}/></div>
   <p>{L('changed_by')}: {row.actor_name||(language==='el'?'Προσωπικό':'Staff')}</p><p>{L('reason')}: {row.reason||'—'}</p>
  </article>)}</div>:<p className="c360-empty" data-testid="c360-relationship-history-empty">{L('no_relationship_changes')}</p>}
  <small>{L('relationship_history_limit')}</small>
 </section>;
};

export default RelationshipHistoryPanel;
