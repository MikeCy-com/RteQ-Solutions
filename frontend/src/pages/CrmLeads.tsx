import React,{useEffect,useState,useCallback} from 'react';
import {api} from '../api';
type Contact={id:string;full_name:string;email:string;phone:string;business_name?:string;status:string;customer_id?:string;first_source?:string};
type Activity={id:string;kind:string;summary:string;created_at:string;details?:Record<string,unknown>};
type Detail=Contact&{activities:Activity[];registrations:any[]};
export default function CrmLeads(){
 const [search,setSearch]=useState(''),[items,setItems]=useState<Contact[]>([]);
 const [selected,setSelected]=useState<Detail|null>(null),[note,setNote]=useState('');
 const [customerId,setCustomerId]=useState(''),[error,setError]=useState(''),[loading,setLoading]=useState(true);
 const refresh=useCallback(()=>{setLoading(true);api<Contact[]>('/crm/leads?search='+encodeURIComponent(search)).then(setItems).catch(e=>setError(e.message)).finally(()=>setLoading(false));},[search]);
 useEffect(()=>{refresh();},[refresh]);
 const open=async(id:string)=>{setError('');try{setSelected(await api<Detail>('/crm/leads/'+encodeURIComponent(id)));}catch(e:any){setError(e.message);}};
 const addNote=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;try{await api('/crm/leads/'+selected.id+'/notes','POST',{note});setNote('');await open(selected.id);}catch(e:any){setError(e.message);}};
 const convert=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;try{await api('/crm/leads/'+selected.id+'/convert','POST',{customer_id:customerId});setCustomerId('');await open(selected.id);refresh();}catch(e:any){setError(e.message);}};
 return <main style={{padding:24}}><h1>CRM · Leads & Contacts</h1><p>Event registrations and pre-customer contact history.</p>
   <input aria-label="Search contacts" placeholder="Search name, email, business, phone" value={search} onChange={e=>setSearch(e.target.value)} style={{width:'100%',maxWidth:480,marginBottom:18}}/>
   {error&&<p role="alert">{error}</p>}
   <div style={{display:'grid',gridTemplateColumns:'minmax(260px,1fr) minmax(320px,2fr)',gap:20}}>
     <section aria-label="Contacts">{loading?<p>Loading…</p>:items.length===0?<p>No contacts found.</p>:items.map(c=><button type="button" key={c.id} onClick={()=>open(c.id)} style={{display:'block',width:'100%',textAlign:'left',padding:14,marginBottom:6,border:'1px solid #777',borderRadius:8,background:'transparent',color:'inherit'}}>
       <strong>{c.full_name}</strong><br/>{c.business_name||c.email}<br/><small>{c.status} · {c.first_source||'unknown'}</small>
     </button>)}</section>
     <section aria-label="Contact profile">{selected?<><h2>{selected.full_name}</h2>
       <p>{selected.email} · {selected.phone}</p><p>{selected.business_name||'Individual'} · {selected.status}</p>
       {selected.customer_id?<p>Customer account: <strong>{selected.customer_id}</strong></p>:<form onSubmit={convert}><label>Existing customer ID <input value={customerId} onChange={e=>setCustomerId(e.target.value)} required/></label><button type="submit">Link to customer</button><p>Creates a link to an existing customer; previous activity is retained.</p></form>}
       <h3>Activity history</h3><ol>{selected.activities.map(a=><li key={a.id}><strong>{a.kind}</strong> · {a.summary}<br/><small>{new Date(a.created_at).toLocaleString()}</small></li>)}</ol>
       <form onSubmit={addNote}><label>Internal note<textarea value={note} onChange={e=>setNote(e.target.value)} maxLength={3000} required/></label><button type="submit">Add note</button></form>
       <h3>Event registrations</h3><ul>{selected.registrations.map(r=><li key={r.id}>{r.event_slug} · {r.session_id} · {r.status}</li>)}</ul>
     </>:<p>Choose a contact to view their activity and event history.</p>}</section>
   </div>
 </main>;
}
