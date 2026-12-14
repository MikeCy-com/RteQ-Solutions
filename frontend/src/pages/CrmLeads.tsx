import React,{useCallback,useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {Search,Users,CalendarDays,Mail,Phone,Building2,Clock3,ArrowUpRight,Send,UserPlus,CheckCircle2,CalendarClock,BriefcaseBusiness,Filter,UserCheck} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {PageHeading,Button,Field,Modal,FormActions,Notice,Empty,Badge,DateText} from '../components/Elements';
import './crm-leads.css';

type Contact={id:string;full_name:string;email:string;phone:string;business_name?:string;status:string;customer_id?:string;first_source?:string;owner_user_id?:string;marketing_consent?:boolean;marketing_opt_in_pending?:boolean;tags?:string[];updated_at?:string};
type Activity={id:string;kind:string;summary:string;created_at:string;due_at?:string;note?:string;details?:Record<string,unknown>};
type EventOption={id:string;slug:string;title:Record<string,string>|string;registration_count:number};
type Appointment={id:string;status:string;requested_at:string;location:string;reason:string};
type Detail=Contact&{activities:Activity[];registrations:any[];appointment_requests:Appointment[]};

const STATUS_OPTIONS=['lead','contacted','qualified','opportunity','lost','customer'];
const SOURCE_OPTIONS=[['all','All sources'],['event','Event registrations'],['manual','Manual leads'],['appointment_request','Appointment requests'],['website_chat','Website chat'],['key_quote','Key quote']];
const sourceName=(source?:string)=>({event:'Event registration',manual:'Manual',appointment_request:'Appointment request',website_chat:'Website chat',key_quote:'Key quote',website:'Website'} as Record<string,string>)[source||'']||source||'Unknown source';
const eventName=(row:EventOption,language:string)=>typeof row.title==='string'?row.title:row.title?.[language]||row.title?.en||row.slug||row.id;
const marketingUrl=(mode:'event'|'selected',eventId:string,ids:string[])=>{
 const params=new URLSearchParams();params.set('audience_mode',mode);
 if(mode==='event')params.set('event_id',eventId);else params.set('contact_ids',ids.slice(0,100).join(','));
 return '/workspace/marketing?'+params.toString();
};

export default function CrmLeads(){
 const{user,language}=useApp();
 const el=language==='el';
 const canManage=['super_admin','admin','sales_manager'].some(role=>user?.roles?.includes(role));
 const canConvert=Boolean(user?.permissions?.includes('customer.write'));
 const canCreateOpportunity=Boolean(user?.permissions?.includes('sales.opportunities.create'));
 const canCreateLead=Boolean(user?.permissions?.includes('sales.opportunities.create'));
 const canMarket=Boolean(user?.permissions?.includes('marketing.write'));
 const [search,setSearch]=useState(''),[source,setSource]=useState('all'),[status,setStatus]=useState('all'),[eventId,setEventId]=useState('');
 const [items,setItems]=useState<Contact[]>([]),[events,setEvents]=useState<EventOption[]>([]);
 const [selected,setSelected]=useState<Detail|null>(null),[selectedIds,setSelectedIds]=useState<string[]>([]);
 const [note,setNote]=useState(''),[customerId,setCustomerId]=useState(''),[assignTo,setAssignTo]=useState('');
 const [error,setError]=useState(''),[loading,setLoading]=useState(true),[saving,setSaving]=useState(false);
 const [followUp,setFollowUp]=useState({title:'',due_at:'',note:''});
 const [newOpen,setNewOpen]=useState(false),[newLead,setNewLead]=useState({full_name:'',email:'',phone:'',business_name:'',tags:'',owner_user_id:''});

 const refresh=useCallback(async()=>{
  setLoading(true);setError('');
  const params=new URLSearchParams();params.set('limit','100');
  if(search.trim())params.set('search',search.trim());
  if(source!=='all')params.set('source',source);
  if(eventId)params.set('event_id',eventId);
  if(status!=='all')params.set('status',status);
  try{setItems(await api<Contact[]>('/crm/leads?'+params.toString()));}
  catch(exception:any){setError(exception?.message||'Could not load CRM contacts.');}
  finally{setLoading(false);}
 },[search,source,eventId,status]);
 useEffect(()=>{const timer=window.setTimeout(()=>void refresh(),220);return()=>window.clearTimeout(timer);},[refresh]);
 useEffect(()=>{api<EventOption[]>('/crm/events').then(setEvents).catch((exception:any)=>setError(exception?.message||'Could not load event filters.'));},[]);

 const open=async(id:string)=>{
  setError('');
  try{const row=await api<Detail>('/crm/leads/'+encodeURIComponent(id));setSelected(row);setAssignTo(row.owner_user_id||'');}
  catch(exception:any){setError(exception?.message||'Could not open this contact.');}
 };
 const addNote=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setSaving(true);try{await api('/crm/leads/'+selected.id+'/notes','POST',{note});setNote('');await open(selected.id);toast.success(el?'Η σημείωση προστέθηκε':'Note added');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const convert=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setSaving(true);try{await api('/crm/leads/'+selected.id+'/convert','POST',{customer_id:customerId});setCustomerId('');await open(selected.id);await refresh();toast.success(el?'Η επαφή συνδέθηκε':'Contact linked');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const createCustomer=async()=>{if(!selected||!window.confirm(el?'Δημιουργία λογαριασμού πελάτη από αυτή την επαφή;':'Create a customer account from this lead?'))return;setSaving(true);setError('');try{await api('/crm/leads/'+selected.id+'/create-customer','POST',{country_code:'CY'});await open(selected.id);await refresh();toast.success(el?'Ο πελάτης δημιουργήθηκε':'Customer created');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const addFollowUp=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setSaving(true);try{await api('/crm/leads/'+selected.id+'/follow-ups','POST',{title:followUp.title,due_at:new Date(followUp.due_at).toISOString(),note:followUp.note});setFollowUp({title:'',due_at:'',note:''});await open(selected.id);toast.success(el?'Η υπενθύμιση προστέθηκε':'Follow-up created');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const updateLead=async(patch:Record<string,unknown>)=>{if(!selected)return;setSaving(true);try{await api('/crm/leads/'+selected.id,'PATCH',patch);await open(selected.id);await refresh();toast.success(el?'Οι αλλαγές αποθηκεύτηκαν':'Changes saved');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const createOpportunity=async()=>{if(!selected)return;setSaving(true);try{const result=await api<{id:string}>('/crm/leads/'+selected.id+'/opportunity','POST',{title:'Follow up: '+selected.full_name,priority:'normal',next_action:'Contact lead and prepare offer'});await open(selected.id);toast.success((el?'Δημιουργήθηκε ευκαιρία πώλησης: ':'Sales opportunity created: ')+result.id);}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const updateAppointment=async(id:string,nextStatus:string)=>{if(!selected)return;setSaving(true);try{await api('/crm/appointment-requests/'+id,'PATCH',{status:nextStatus,note:''});await open(selected.id);toast.success(el?'Η αίτηση ενημερώθηκε':'Appointment request updated');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const suppressMarketing=async()=>{if(!selected||!window.confirm(el?'Αφαίρεση αυτής της επαφής από το marketing;':'Withdraw this contact from marketing messages?'))return;setSaving(true);try{await api('/crm/leads/'+selected.id+'/marketing-consent','POST',{consent:false,reason:'Contact requested removal from marketing'});await open(selected.id);toast.success(el?'Η συγκατάθεση αφαιρέθηκε':'Marketing consent withdrawn');}catch(exception:any){setError(exception.message);}finally{setSaving(false);}};
 const createLead=async(e:React.FormEvent)=>{
  e.preventDefault();setSaving(true);setError('');
  const payload:any={full_name:newLead.full_name.trim(),email:newLead.email.trim()||null,phone:newLead.phone.trim(),business_name:newLead.business_name.trim(),tags:newLead.tags.split(',').map(x=>x.trim()).filter(Boolean)};
  if(canManage&&newLead.owner_user_id.trim())payload.owner_user_id=newLead.owner_user_id.trim();
  try{const row=await api<Contact>('/crm/leads','POST',payload);setNewOpen(false);setNewLead({full_name:'',email:'',phone:'',business_name:'',tags:'',owner_user_id:''});await refresh();await open(row.id);toast.success(el?'Η νέα επαφή δημιουργήθηκε':'Manual lead created');}
  catch(exception:any){setError(exception?.message||'Could not create lead.');}
  finally{setSaving(false);}
 };
 const toggleSelected=(id:string)=>setSelectedIds(current=>current.includes(id)?current.filter(x=>x!==id):current.length>=100?current:current.concat(id));
 const selectedEvent=events.find(row=>row.id===eventId);
 const selectedCount=selectedIds.length;
 const eventCampaignHref=eventId?marketingUrl('event',eventId,[]):'';
 const selectedCampaignHref=selectedCount?marketingUrl('selected','',selectedIds):'';
 const visibleEventCount=items.filter(row=>row.first_source==='event').length;
 const manualCount=items.filter(row=>row.first_source==='manual').length;
 const consentedCount=items.filter(row=>row.marketing_consent===true&&!row.marketing_opt_in_pending).length;

 return <main className="crm-leads-page">
  <PageHeading title={el?'CRM · Επαφές και υποψήφιοι':'CRM · Leads & Contacts'} subtitle={el?'Συγκεντρωμένη εικόνα επαφών, εγγραφών εκδηλώσεων και εμπορικών ενεργειών.' :'One workspace for event registrations, inbound enquiries, manual leads and sales follow-up.'} action={canCreateLead&&<Button data-testid="crm-lead-create" onClick={()=>setNewOpen(true)}><UserPlus size={17}/>{el?'Νέα επαφή':'Add lead'}</Button>}/>
  <div className="crm-kpi-grid">
   <article><span>{el?'Επαφές στην προβολή':'Contacts in view'}</span><strong>{loading?'—':items.length}</strong><small>{el?'Με βάση τα τρέχοντα φίλτρα':'Based on current filters'}</small></article>
   <article><span>{el?'Εγγραφές εκδηλώσεων':'Event leads'}</span><strong>{loading?'—':visibleEventCount}</strong><small><CalendarDays size={13}/> {el?'Από εκδηλώσεις':'From events'}</small></article>
   <article><span>{el?'Χειροκίνητες επαφές':'Manual leads'}</span><strong>{loading?'—':manualCount}</strong><small><UserPlus size={13}/> {el?'Προστέθηκαν από την ομάδα':'Added by your team'}</small></article>
   <article><span>{el?'Επαληθευμένη συγκατάθεση':'Marketing consent'}</span><strong>{loading?'—':consentedCount}</strong><small><CheckCircle2 size={13}/> {el?'Μόνο ενεργές εγγραφές':'Active consent only'}</small></article>
  </div>
  <section className="crm-leads-toolbar" aria-label={el?'Φίλτρα CRM':'CRM filters'}>
   <label className="crm-search"><Search size={18}/><input aria-label="Search contacts" placeholder={el?'Αναζήτηση ονόματος, email, επιχείρησης ή τηλεφώνου':'Search name, email, business or phone'} value={search} onChange={e=>setSearch(e.target.value)}/></label>
   <Field label={el?'Πηγή':'Source'}><select data-testid="crm-source-filter" value={source} onChange={e=>{setSource(e.target.value);if(e.target.value!=='event')setEventId('');}}>{SOURCE_OPTIONS.map(([value,label])=><option key={value} value={value}>{el&&value==='all'?'Όλες οι πηγές':el&&value==='event'?'Εγγραφές εκδηλώσεων':el&&value==='manual'?'Χειροκίνητες επαφές':label}</option>)}</select></Field>
   <Field label={el?'Εκδήλωση':'Event'}><select data-testid="crm-event-filter" value={eventId} onChange={e=>{setEventId(e.target.value);if(e.target.value)setSource('event');}}><option value="">{el?'Όλες οι εκδηλώσεις':'All events'}</option>{events.map(row=><option key={row.id} value={row.id}>{eventName(row,language)} · {row.registration_count}</option>)}</select></Field>
   <Field label={el?'Κατάσταση':'Status'}><select data-testid="crm-status-filter" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">{el?'Όλες':'All statuses'}</option>{STATUS_OPTIONS.map(value=><option key={value} value={value}>{value}</option>)}</select></Field>
  </section>
  {error&&<Notice tone="warning"><span role="alert">{error}</span></Notice>}
  <div className="crm-selection-bar">
   <span><Filter size={16}/>{selectedCount?selectedCount+' '+(el?'επιλεγμένες επαφές':'contacts selected'):(el?'Επιλέξτε επαφές για ενέργειες':'Select contacts to take action')}</span>
   {canMarket&&selectedEvent&&<Link className="btn secondary small" to={eventCampaignHref}><Send size={15}/>{el?'Προσχέδιο marketing εκδήλωσης':'Prepare event campaign'}</Link>}
   {canMarket&&selectedCount>0&&<Link className="btn secondary small" to={selectedCampaignHref}><Send size={15}/>{el?'Προσχέδιο για επιλεγμένες':'Prepare selected campaign'}</Link>}
   {selectedCount>0&&<button type="button" className="crm-clear-selection" onClick={()=>setSelectedIds([])}>{el?'Καθαρισμός':'Clear selection'}</button>}
   {canMarket&&<span className="crm-consent-hint">{el?'Οι καμπάνιες παραμένουν προσχέδια και περιλαμβάνουν μόνο επαφές με έγκυρη συγκατάθεση.':'Campaigns stay draft-only and previews include only contacts with verified, active consent.'}</span>}
  </div>
  <div className="crm-leads-layout">
   <section className="crm-contact-directory" aria-label={el?'Επαφές':'Contacts'}>
    <header><div><h2>{el?'Επαφές':'Contacts'}</h2><p>{loading?(el?'Φόρτωση…':'Loading…'):items.length+' '+(el?'εγγραφές':'records')+' · '+events.length+' '+(el?'εκδηλώσεις':'events')}</p></div><Users size={20}/></header>
    <div className="crm-contact-list" aria-live="polite">
     {loading?<div className="crm-list-empty">{el?'Φόρτωση επαφών…':'Loading contacts…'}</div>:items.length===0?<Empty title={el?'Δεν βρέθηκαν επαφές':'No contacts found'} detail={el?'Δοκιμάστε διαφορετικά φίλτρα ή προσθέστε μια νέα επαφή.':'Try different filters or add a new lead.'}/>:items.map(contact=><article key={contact.id} className={'crm-contact-row'+(selected?.id===contact.id?' is-active':'')} data-testid={'crm-contact-'+contact.id}>
      <input type="checkbox" aria-label={(el?'Επιλογή ':'Select ')+contact.full_name} checked={selectedIds.includes(contact.id)} onChange={()=>toggleSelected(contact.id)}/>
      <button type="button" className="crm-contact-open" onClick={()=>void open(contact.id)}>
       <span className="crm-contact-avatar">{(contact.full_name||'?').trim().slice(0,1).toUpperCase()}</span>
       <span className="crm-contact-main"><strong>{contact.full_name}</strong><small>{contact.business_name||contact.email||contact.phone||'—'}</small><span className="crm-contact-meta"><Badge value={contact.status}/><em>{sourceName(contact.first_source)}</em></span></span>
       <ArrowUpRight size={16}/>
      </button>
     </article>)}
    </div>
   </section>
   <section className="crm-contact-detail" aria-label={el?'Προφίλ επαφής':'Contact profile'}>
    {selected?<div className="crm-detail-scroll">
     <header className="crm-detail-heading"><div className="crm-contact-avatar large">{(selected.full_name||'?').trim().slice(0,1).toUpperCase()}</div><div><div className="crm-detail-title"><h2>{selected.full_name}</h2><Badge value={selected.status}/></div><p>{selected.business_name|| (el?'Ιδιώτης':'Individual')} · {sourceName(selected.first_source)}</p></div></header>
     <div className="crm-contact-facts"><div><Mail size={15}/><span>{selected.email||'—'}</span></div><div><Phone size={15}/><span>{selected.phone||'—'}</span></div><div><Building2 size={15}/><span>{selected.business_name||'—'}</span></div><div><UserCheck size={15}/><span>{selected.owner_user_id|| (el?'Χωρίς ανάθεση':'Unassigned')}</span></div></div>
     <section className="crm-detail-card crm-consent-card"><div><strong>{el?'Κατάσταση συγκατάθεσης marketing':'Marketing consent'}</strong><Badge value={selected.marketing_consent?'confirmed':selected.marketing_opt_in_pending?'pending':'not subscribed'}/></div><p>{selected.marketing_consent?(el?'Η επαφή έχει επιβεβαιώσει συγκατάθεση.':'This contact has confirmed marketing consent.'):selected.marketing_opt_in_pending?(el?'Αναμένεται επιβεβαίωση email.':'Email confirmation is pending.'):(el?'Δεν υπάρχει συγκατάθεση. Δεν θα προστεθεί σε καμπάνια.':'No consent recorded. This contact will not be included in campaign previews.')}</p>{(selected.marketing_consent||selected.marketing_opt_in_pending)&&<Button variant="secondary small" disabled={saving} onClick={()=>void suppressMarketing()}>{el?'Αφαίρεση από marketing':'Withdraw marketing consent'}</Button>}</section>
     {canManage&&<section className="crm-detail-card"><h3>{el?'Διαχείριση πωλήσεων':'Sales ownership'}</h3><div className="crm-form-grid"><Field label={el?'Κατάσταση lead':'Lead status'}><select value={selected.status} disabled={Boolean(selected.customer_id)||saving} onChange={e=>void updateLead({status:e.target.value})}>{STATUS_OPTIONS.filter(value=>value!=='customer'||selected.customer_id).map(value=><option value={value} key={value}>{value}</option>)}</select></Field><Field label={el?'ID υπεύθυνου πωλήσεων':'Assigned sales member ID'}><input value={assignTo} onChange={e=>setAssignTo(e.target.value)} placeholder="Staff user ID"/></Field></div><Button variant="secondary small" disabled={saving} onClick={()=>void updateLead({owner_user_id:assignTo||null})}>{el?'Αποθήκευση ανάθεσης':'Save assignment'}</Button></section>}
     <section className="crm-detail-card"><h3>{el?'Λογαριασμός πελάτη':'Customer account'}</h3>{selected.customer_id?<p className="crm-linked-customer"><CheckCircle2 size={16}/> {el?'Συνδεδεμένος πελάτης':'Linked customer'} · <strong>{selected.customer_id}</strong></p>:<>{canConvert&&<form className="crm-inline-form" onSubmit={convert}><Field label={el?'Σύνδεση υπάρχοντος customer ID':'Link existing customer ID'}><input value={customerId} onChange={e=>setCustomerId(e.target.value)} required/></Field><Button type="submit" variant="secondary" disabled={saving}>{el?'Σύνδεση':'Link customer'}</Button></form>}{canConvert&&<Button variant="secondary small" disabled={saving} onClick={()=>void createCustomer()}><UserPlus size={15}/>{el?'Δημιουργία πελάτη':'Create customer from lead'}</Button>}</>}</section>
     {canCreateOpportunity&&<section className="crm-detail-card crm-sales-actions"><h3>{el?'Ευκαιρίες πώλησης':'Sales opportunities'}</h3><Button disabled={saving} onClick={()=>void createOpportunity()}><BriefcaseBusiness size={15}/>{el?'Δημιουργία ευκαιρίας':'Create sales opportunity'}</Button><Link to="/workspace/sales" className="text-link">{el?'Άνοιγμα pipeline':'Open sales pipeline'}<ArrowUpRight size={15}/></Link></section>}
     <section className="crm-detail-card"><h3>{el?'Ιστορικό δραστηριοτήτων':'Activity history'}</h3>{selected.activities?.length?<ol className="crm-activity-list">{selected.activities.map(activity=><li key={activity.id}><span className="crm-activity-dot"/><div><strong>{activity.kind.replaceAll('_',' ')}</strong><p>{activity.summary}</p><small><DateText value={activity.created_at}/></small>{activity.due_at&&<small><Clock3 size={12}/> {new Date(activity.due_at).toLocaleString()}</small>}</div></li>)}</ol>:<p className="crm-muted">{el?'Δεν υπάρχουν δραστηριότητες ακόμη.':'No activity recorded yet.'}</p>}<form className="crm-note-form" onSubmit={addNote}><Field label={el?'Εσωτερική σημείωση':'Internal note'}><textarea value={note} onChange={e=>setNote(e.target.value)} maxLength={3000} required rows={3}/></Field><Button type="submit" variant="secondary" disabled={saving||!note.trim()}>{el?'Προσθήκη σημείωσης':'Add note'}</Button></form></section>
     <section className="crm-detail-card"><h3>{el?'Επόμενη ενέργεια':'Next follow-up'}</h3><form className="crm-followup-form" onSubmit={addFollowUp}><Field label={el?'Ενέργεια':'Action'}><input value={followUp.title} minLength={3} maxLength={200} required onChange={e=>setFollowUp({...followUp,title:e.target.value})}/></Field><Field label={el?'Ημερομηνία και ώρα':'Due date and time'}><input type="datetime-local" required value={followUp.due_at} onChange={e=>setFollowUp({...followUp,due_at:e.target.value})}/></Field><Field label={el?'Λεπτομέρειες':'Details'}><textarea maxLength={1000} rows={2} value={followUp.note} onChange={e=>setFollowUp({...followUp,note:e.target.value})}/></Field><Button type="submit" variant="secondary" disabled={saving}><CalendarClock size={15}/>{el?'Δημιουργία follow-up':'Create follow-up'}</Button></form></section>
     <section className="crm-detail-card"><h3>{el?'Αιτήματα ραντεβού':'Appointment requests'}</h3>{selected.appointment_requests?.length?selected.appointment_requests.map(request=><article className="crm-appointment-card" key={request.id}><div><strong>{new Date(request.requested_at).toLocaleString(el?'el-GR':'en-GB')}</strong><Badge value={request.status}/></div><p>{request.location}</p><small>{request.reason}</small><Field label={el?'Κατάσταση':'Status'}><select value={request.status} disabled={saving} onChange={e=>void updateAppointment(request.id,e.target.value)}>{['contacted','confirmed','declined','cancelled'].map(value=><option key={value} value={value}>{value}</option>)}</select></Field></article>):<p className="crm-muted">{el?'Δεν υπάρχουν αιτήματα.':'No appointment requests.'}</p>}</section>
     <section className="crm-detail-card"><h3>{el?'Εγγραφές εκδηλώσεων':'Event registrations'}</h3>{selected.registrations?.length?<div className="crm-event-registration-list">{selected.registrations.map(registration=><article key={registration.id}><CalendarDays size={16}/><div><strong>{registration.event_slug||registration.event_id}</strong><p>{registration.session_id||'—'}</p><small>{registration.status}</small></div></article>)}</div>:<p className="crm-muted">{el?'Δεν υπάρχουν εγγραφές εκδηλώσεων.':'No event registrations.'}</p>}</section>
    </div>:<div className="crm-detail-placeholder"><Users size={30}/><h2>{el?'Επιλέξτε επαφή':'Select a contact'}</h2><p>{el?'Δείτε το ιστορικό, διαχειριστείτε follow-ups και δημιουργήστε ευκαιρίες πώλησης.':'Review activity, manage follow-ups and create sales opportunities from one profile.'}</p></div>}
   </section>
  </div>
  {newOpen&&<Modal open onClose={()=>setNewOpen(false)} title={el?'Νέα χειροκίνητη επαφή':'Add a manual lead'}><form className="crm-new-lead-form" onSubmit={createLead}><div className="crm-form-grid"><Field label={el?'Ονοματεπώνυμο':'Full name'}><input required minLength={2} maxLength={160} value={newLead.full_name} onChange={e=>setNewLead({...newLead,full_name:e.target.value})}/></Field><Field label={el?'Επιχείρηση':'Business name'}><input maxLength={180} value={newLead.business_name} onChange={e=>setNewLead({...newLead,business_name:e.target.value})}/></Field><Field label="Email"><input type="email" value={newLead.email} onChange={e=>setNewLead({...newLead,email:e.target.value})}/></Field><Field label={el?'Τηλέφωνο':'Phone'}><input value={newLead.phone} onChange={e=>setNewLead({...newLead,phone:e.target.value})}/></Field><Field label={el?'Ετικέτες (με κόμμα)':'Tags (comma separated)'}><input value={newLead.tags} onChange={e=>setNewLead({...newLead,tags:e.target.value})} placeholder="fleet, workshop, tuning"/></Field>{canManage&&<Field label={el?'ID υπεύθυνου πωλήσεων':'Assigned sales member ID'}><input value={newLead.owner_user_id} onChange={e=>setNewLead({...newLead,owner_user_id:e.target.value})}/></Field>}</div><Notice>{el?'Η χειροκίνητη επαφή δεν εγγράφεται αυτόματα στο marketing. Η συγκατάθεση πρέπει να δοθεί και να επιβεβαιωθεί από την ίδια την επαφή.':'Manual leads are not subscribed to marketing. Consent must be explicitly provided and verified by the contact.'}</Notice><FormActions busy={saving} onClose={()=>setNewOpen(false)}/></form></Modal>}
 </main>;
}
