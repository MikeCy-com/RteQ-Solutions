import React,{useEffect,useState,useCallback} from 'react';
import {api} from '../api';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
type Contact={id:string;full_name:string;email:string;phone:string;business_name?:string;status:string;customer_id?:string;first_source?:string;owner_user_id?:string;marketing_consent?:boolean;marketing_opt_in_pending?:boolean};
type Activity={id:string;kind:string;summary:string;created_at:string;details?:Record<string,unknown>};
type Detail=Contact&{activities:Activity[];registrations:any[];appointment_requests:{id:string;status:string;requested_at:string;location:string;reason:string}[]};
export default function CrmLeads(){
 const {user}=useApp();
 const canManage=['super_admin','admin','sales_manager'].some(role=>user?.roles?.includes(role));
 const canConvert=Boolean(user?.permissions?.includes('customer.write'));
 const canCreateOpportunity=Boolean(user?.permissions?.includes('sales.opportunities.create'));
 const [search,setSearch]=useState(''),[items,setItems]=useState<Contact[]>([]);
 const [selected,setSelected]=useState<Detail|null>(null),[note,setNote]=useState('');
 const [customerId,setCustomerId]=useState(''),[error,setError]=useState(''),[loading,setLoading]=useState(true);
 const [followUp,setFollowUp]=useState({title:'',due_at:'',note:''});
 const [assignTo,setAssignTo]=useState('');
 const refresh=useCallback(()=>{setLoading(true);api<Contact[]>('/crm/leads?search='+encodeURIComponent(search)).then(setItems).catch(e=>setError(e.message)).finally(()=>setLoading(false));},[search]);
 useEffect(()=>{refresh();},[refresh]);
 const open=async(id:string)=>{setError('');try{setSelected(await api<Detail>('/crm/leads/'+encodeURIComponent(id)));}catch(e:any){setError(e.message);}};
 const addNote=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;try{await api('/crm/leads/'+selected.id+'/notes','POST',{note});setNote('');await open(selected.id);}catch(e:any){setError(e.message);}};
 const convert=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;try{await api('/crm/leads/'+selected.id+'/convert','POST',{customer_id:customerId});setCustomerId('');await open(selected.id);refresh();}catch(e:any){setError(e.message);}};
 const createCustomer=async()=>{if(!selected||!window.confirm('Create a customer account from this lead?'))return;setError('');try{await api('/crm/leads/'+selected.id+'/create-customer','POST',{country_code:'CY'});await open(selected.id);refresh();}catch(e:any){setError(e.message);}};
 const addFollowUp=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;try{await api('/crm/leads/'+selected.id+'/follow-ups','POST',{title:followUp.title,due_at:new Date(followUp.due_at).toISOString(),note:followUp.note});setFollowUp({title:'',due_at:'',note:''});await open(selected.id);}catch(e:any){setError(e.message);}};
 const updateLead=async(patch:Record<string,unknown>)=>{if(!selected)return;try{await api('/crm/leads/'+selected.id,'PATCH',patch);await open(selected.id);refresh();}catch(e:any){setError(e.message);}};
 const createOpportunity=async()=>{if(!selected)return;try{const result=await api<{id:string}>('/crm/leads/'+selected.id+'/opportunity','POST',{title:'Follow up: '+selected.full_name,priority:'normal',next_action:'Contact lead and prepare offer'});await open(selected.id);setError('Sales opportunity created: '+result.id);}catch(e:any){setError(e.message);}};
 const updateAppointment=async(id:string,status:string)=>{if(!selected)return;try{await api('/crm/appointment-requests/'+id,'PATCH',{status,note:''});await open(selected.id);}catch(e:any){setError(e.message);}};
 const suppressMarketing=async()=>{if(!selected||!window.confirm('Withdraw this contact from marketing messages?'))return;try{await api('/crm/leads/'+selected.id+'/marketing-consent','POST',{consent:false,reason:'Contact requested removal from marketing'});await open(selected.id);}catch(e:any){setError(e.message);}};
 return <main style={{padding:24}}><h1>CRM · Leads & Contacts</h1><p>Event registrations and pre-customer contact history.</p>
   <input aria-label="Search contacts" placeholder="Search name, email, business, phone" value={search} onChange={e=>setSearch(e.target.value)} style={{width:'100%',maxWidth:480,marginBottom:18}}/>
   {error&&<p role="alert">{error}</p>}
   <div style={{display:'grid',gridTemplateColumns:'minmax(260px,1fr) minmax(320px,2fr)',gap:20}}>
     <section aria-label="Contacts">{loading?<p>Loading…</p>:items.length===0?<p>No contacts found.</p>:items.map(c=><button type="button" key={c.id} onClick={()=>open(c.id)} style={{display:'block',width:'100%',textAlign:'left',padding:14,marginBottom:6,border:'1px solid #777',borderRadius:8,background:'transparent',color:'inherit'}}>
       <strong>{c.full_name}</strong><br/>{c.business_name||c.email}<br/><small>{c.status} · {c.first_source||'unknown'}</small>
     </button>)}</section>
     <section aria-label="Contact profile">{selected?<><h2>{selected.full_name}</h2>
       <p>{selected.email} · {selected.phone}</p><p>{selected.business_name||'Individual'} · {selected.status}</p>
       <p>Marketing: {selected.marketing_consent?'Confirmed consent':selected.marketing_opt_in_pending?'Pending verification':'Not subscribed'}</p>
       <button type="button" onClick={suppressMarketing}>Withdraw marketing consent</button>
       {canManage&&<div style={{marginTop:14}}>
         <label>Lead status <select value={selected.status} disabled={Boolean(selected.customer_id)} onChange={e=>updateLead({status:e.target.value})}>
           {['lead','contacted','qualified','opportunity','lost'].map(status=><option value={status} key={status}>{status}</option>)}
           {selected.customer_id&&<option value="customer">customer</option>}
         </select></label>
         <label>Assigned sales member ID <input placeholder="Staff user ID" value={assignTo} onChange={e=>setAssignTo(e.target.value)}/></label>
         <button type="button" onClick={()=>updateLead({owner_user_id:assignTo||null})}>Save assignment</button>
       </div>}
       {selected.customer_id?<p>Customer account: <strong>{selected.customer_id}</strong></p>:canConvert?<><form onSubmit={convert}><label>Existing customer ID <input value={customerId} onChange={e=>setCustomerId(e.target.value)} required/></label><button type="submit">Link to customer</button><p>Links an existing account without removing CRM history.</p></form><button type="button" onClick={createCustomer}>Create new customer from lead</button></>:null}
       {canCreateOpportunity&&<p><button type="button" onClick={createOpportunity}>Create Sales opportunity</button> <Link to="/workspace/sales">View Sales pipeline</Link></p>}
       <h3>Activity history</h3><ol>{selected.activities.map(a=><li key={a.id}><strong>{a.kind}</strong> · {a.summary}<br/><small>{new Date(a.created_at).toLocaleString()}</small></li>)}</ol>
       <form onSubmit={addNote}><label>Internal note<textarea value={note} onChange={e=>setNote(e.target.value)} maxLength={3000} required/></label><button type="submit">Add note</button></form>
       <h3>Create follow-up</h3>
       <form onSubmit={addFollowUp}><label>Action <input value={followUp.title} minLength={3} maxLength={200} required onChange={e=>setFollowUp({...followUp,title:e.target.value})}/></label>
         <label>Due date and time <input type="datetime-local" required value={followUp.due_at} onChange={e=>setFollowUp({...followUp,due_at:e.target.value})}/></label>
         <label>Details <textarea maxLength={1000} value={followUp.note} onChange={e=>setFollowUp({...followUp,note:e.target.value})}/></label>
         <button type="submit">Create follow-up</button>
       </form>
       <h3>Appointment requests</h3>
       {selected.appointment_requests?.length?selected.appointment_requests.map(r=><article key={r.id} style={{padding:12,border:'1px solid #999',borderRadius:8,marginBottom:8}}>
         <strong>{new Date(r.requested_at).toLocaleString()}</strong> · {r.location}
         <p>{r.reason}</p><label>Status <select value={r.status} onChange={e=>updateAppointment(r.id,e.target.value)}>
           {['requested','contacted','confirmed','declined','cancelled'].map(status=><option key={status} value={status}>{status}</option>)}
         </select></label>
       </article>):<p>No appointment requests.</p>}
       <h3>Event registrations</h3><ul>{selected.registrations.map(r=><li key={r.id}>{r.event_slug} · {r.session_id} · {r.status}</li>)}</ul>
     </>:<p>Choose a contact to view their activity and event history.</p>}</section>
   </div>
 </main>;
}
