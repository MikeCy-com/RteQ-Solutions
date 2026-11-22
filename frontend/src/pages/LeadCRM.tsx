import React,{useState} from 'react';
import {Link,useParams} from 'react-router-dom';
import {api} from '../api';
import {useResourceEffect} from '../hooks';

export default function LeadCRM(){
 const {id}=useParams();
 const [leads,setLeads]=useState<any[]>([]);
 const [detail,setDetail]=useState<any>(null);
 const [error,setError]=useState('');
 const [customerId,setCustomerId]=useState('');
 const [busy,setBusy]=useState(false);
 const [stage,setStage]=useState('new');
 const [notes,setNotes]=useState('');
 const reload=()=>{api('/crm/leads').then(setLeads).catch((e:any)=>setError(e.message));};
 const load=()=>{if(id)api('/crm/leads/'+encodeURIComponent(id)).then((v:any)=>{setDetail(v);setStage(v.stage||'new');}).catch((e:any)=>setError(e.message));};
 useResourceEffect(()=>{reload();},[]);
 useResourceEffect(()=>{load();},[id]);
 async function save(){
  if(!id)return;
  setBusy(true);setError('');
  try{await api('/crm/leads/'+encodeURIComponent(id),'PATCH',{stage,notes});setNotes('');load();reload();}
  catch(e:any){setError(e.message)}finally{setBusy(false)}
 }
 async function convert(){
  if(!id)return;
  setBusy(true);setError('');
  try{await api('/crm/leads/'+encodeURIComponent(id)+'/convert','POST');load();reload();}
  catch(e:any){setError(e.message)}finally{setBusy(false)}
 }
 async function link(){
  if(!id||!customerId.trim())return;
  setBusy(true);setError('');
  try{await api('/crm/leads/'+encodeURIComponent(id)+'/link-customer','POST',{customer_id:customerId.trim()});load();reload();}
  catch(e:any){setError(e.message)}finally{setBusy(false)}
 }
 return <main className="workspace-content" style={{padding:24}}>
 <h1>Lead CRM</h1><p>Non-customer contacts from events, website enquiries and chats. Conversion preserves their activity history.</p>
 {error&&<p role="alert">{error}</p>}
 {id&&detail?<section style={{display:'grid',gap:16,maxWidth:760}}>
 <Link to="/workspace/leads">← All leads</Link>
 <h2>{detail.name}</h2>
 <dl><dt>Email</dt><dd>{detail.email||'—'}</dd><dt>Phone</dt><dd>{detail.phone||'—'}</dd><dt>Business</dt><dd>{detail.business_name||'—'}</dd><dt>Sources</dt><dd>{(detail.sources||[]).join(', ')}</dd><dt>Marketing consent</dt><dd>{detail.marketing_consent?'Opted in':'Not opted in'}</dd></dl>
 {detail.customer_id?<Link to={'/workspace/customers/'+detail.customer_id}>Linked customer profile</Link>:<div style={{display:'grid',gap:8}}>
 <label>Customer ID (create or find an existing customer first)<input value={customerId} onChange={e=>setCustomerId(e.target.value)}/></label>
 <button disabled={busy||!customerId.trim()} onClick={link}>Link to verified customer</button><button disabled={busy} onClick={convert}>Convert to new customer</button></div>}
 <label>Stage <select value={stage} onChange={e=>setStage(e.target.value)}>
 {['new','contacted','qualified','opportunity','lost'].map(value=><option key={value} value={value}>{value}</option>)}
 </select></label>
 <label>Internal note <textarea value={notes} onChange={e=>setNotes(e.target.value)} maxLength={2000}/></label>
 <button disabled={busy} onClick={save}>Save stage and note</button>
 <h3>Activity history</h3>
 <ol>{(detail.activities||[]).map((a:any)=><li key={a.id}>{new Date(a.created_at).toLocaleString()} · {a.kind} · {a.source} {a.notes&&(' — '+a.notes)} {a.source==='event_registration'&&' (event registration)'} </li>)}</ol>
 </section>:<section>
 <h2>Contacts ({leads.length})</h2><table><thead><tr><th>Name</th><th>Email</th><th>Business</th><th>Stage</th><th>Source</th></tr></thead><tbody>
 {leads.map(lead=><tr key={lead.id}><td><Link to={'/workspace/leads/'+lead.id}>{lead.name}</Link></td><td>{lead.email}</td><td>{lead.business_name||'—'}</td><td>{lead.stage}</td><td>{(lead.sources||[]).join(', ')}</td></tr>)}
 </tbody></table>
 </section>}
 </main>;
}
