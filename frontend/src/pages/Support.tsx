import React,{useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {Plus,ArrowUpRight,Paperclip} from 'lucide-react';
import {toast} from 'sonner';
import {api,uploadFile} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import SupportRoutingRules from '../components/SupportRoutingRules';
import SupportSLAPolicy from '../components/SupportSLAPolicy';
import SupportSLAReport from '../components/SupportSLAReport';
import SupportTicketNotifications from '../components/SupportTicketNotifications';
import {PageHeading,Button,Modal,Field,FormActions,Badge,Empty,SearchInput,DateText,Notice} from '../components/Elements';

const newForm=()=>({customer_id:'',vehicle_id:'',tool_id:'',subject:'',description:'',category:'technical',priority:'normal'});
const acceptedAttachments='.pdf,.png,.jpg,.jpeg,.txt,.log,.csv';

export default function Support(){
 const{t,user,error,language}=useApp();
 const portal=useLocation().pathname.startsWith('/portal');
 const[rows,setRows]=useState<any[]>([]),[customers,setCustomers]=useState<any[]>([]),[vehicles,setVehicles]=useState<any[]>([]),[tools,setTools]=useState<any[]>([]);
 const[open,setOpen]=useState(false),[busy,setBusy]=useState(false),[optionsBusy,setOptionsBusy]=useState(false),[search,setSearch]=useState(''),[f,setF]=useState<any>(newForm()),[files,setFiles]=useState<File[]>([]);
 const load=()=>api('/support/tickets').then(setRows).catch(error);
 useResourceEffect(()=>{load();if(!portal)api('/customers').then(setCustomers).catch(error);},[portal,user.id]);
 const loadOptions=async(customerId='')=>{
  if(!portal&&!customerId){setVehicles([]);setTools([]);return;}
  setOptionsBusy(true);
  try{const query=customerId?`?customer_id=${encodeURIComponent(customerId)}`:'';const data:any=await api(`/support/ticket-options${query}`);setVehicles(data.vehicles||[]);setTools(data.tools||[]);}
  catch(e){setVehicles([]);setTools([]);error(e);}
  finally{setOptionsBusy(false);}
 };
 const beginCreate=()=>{setF(newForm());setFiles([]);setOpen(true);if(portal)void loadOptions();else{setVehicles([]);setTools([]);}};
 const visible=rows.filter(x=>(x.subject+x.ticket_no+x.customer_name).toLowerCase().includes(search.toLowerCase()));
 const attachmentStatus=(count:number)=>language==='el'?`${count} συνημμένα μεταφορτώθηκαν`:`${count} attachment${count===1?'':'s'} uploaded`;
 const slaLabel=(state:string)=>language==='el'?({pending:'Σε αναμονή',met:'Εντός στόχου',breached:'Εκπρόθεσμη',paused:'Παύση'} as any)[state]||state:state;
 return <>
  <PageHeading title={t('support')} subtitle={t('support_subtitle')} action={<Button data-testid="new-ticket-button" onClick={beginCreate}><Plus size={17}/>{t('new_ticket')}</Button>}/>
  {portal&&<SupportTicketNotifications/>}
  {visible.length?<><div className="table-toolbar"><SearchInput value={search} onChange={setSearch} placeholder={t('search')}/><span data-testid="ticket-count">{rows.length} {t('support')}</span></div><div className="table-wrap"><table><thead><tr>{['reference','subject','customer','priority','status','sla','date','actions'].map(k=><th key={k}>{k==='sla'?'SLA':t(k)}</th>)}</tr></thead><tbody>{visible.map(r=><tr key={r.id} data-testid={`ticket-row-${r.id}`}><td><span className="mono">{r.ticket_no}</span></td><td><Link data-testid={`open-ticket-${r.id}`} className="text-link" to={`${portal?'/portal':'/workspace'}/support/${r.id}`}>{r.subject}</Link></td><td>{r.customer_name}</td><td><span className={`priority priority-${r.priority}`}>{t(r.priority)}</span></td><td><Badge value={r.status}/></td><td>{r.sla?.configured?<span className={`support-sla-state support-sla-${r.sla.first_response_state}`} data-testid={`ticket-sla-${r.id}`}>{slaLabel(r.sla.first_response_state)} · {slaLabel(r.sla.resolution_state)}</span>:'—'}</td><td><DateText value={r.created_at}/></td><td><ArrowUpRight size={16}/></td></tr>)}</tbody></table></div></>:<Empty/>}
  {!portal&&user.permissions?.includes('support.assign')&&<><SupportSLAReport/><SupportRoutingRules/><SupportSLAPolicy/></>}
  <Modal open={open} onClose={()=>setOpen(false)} title={t('new_ticket')}>
   <form onSubmit={async e=>{e.preventDefault();setBusy(true);try{const ticket:any=await api('/support/tickets','POST',{...f,customer_id:portal?null:f.customer_id,vehicle_id:f.vehicle_id||null,tool_id:f.tool_id||null});let failures=0;for(const file of files){try{await uploadFile(`/support/tickets/${ticket.id}/attachments`,file);}catch{failures++;}}toast.success(t('created'));if(failures)toast.error(language==='el'?`Αποτυχία μεταφόρτωσης ${failures} συνημμένων. Ανοίξτε το αίτημα για επανάληψη.`:`${failures} attachment${failures===1?'':'s'} could not be uploaded. Open the request to retry.`);else if(files.length)toast.success(attachmentStatus(files.length));setOpen(false);setFiles([]);load();}catch(e){error(e);}finally{setBusy(false);}}}>
    {!portal&&<Field label={t('customer')}><select data-testid="ticket-customer" required value={f.customer_id} onChange={e=>{const customer_id=e.target.value;setF({...f,customer_id,vehicle_id:'',tool_id:''});void loadOptions(customer_id);}}><option value="">—</option>{customers.map(c=><option key={c.id} value={c.id}>{c.business_name}</option>)}</select></Field>}
    <div className="form-grid"><Field label={t('vehicle')}><select data-testid="ticket-vehicle" disabled={optionsBusy||!vehicles.length} value={f.vehicle_id} onChange={e=>setF({...f,vehicle_id:e.target.value})}><option value="">{optionsBusy?t('loading'):t('none')}</option>{vehicles.map(v=><option key={v.id} value={v.id}>{[v.year,v.make,v.model,v.engine].filter(Boolean).join(' ')}</option>)}</select></Field><Field label={t('tools')}><select data-testid="ticket-tool" disabled={optionsBusy||!tools.length} value={f.tool_id} onChange={e=>setF({...f,tool_id:e.target.value})}><option value="">{optionsBusy?t('loading'):t('none')}</option>{tools.map(x=><option key={x.id} value={x.id}>{[x.name,x.brand,x.sku].filter(Boolean).join(' · ')}</option>)}</select></Field></div>
    <Field label={t('subject')}><input data-testid="ticket-subject" required minLength={3} value={f.subject} onChange={e=>setF({...f,subject:e.target.value})}/></Field>
    <div className="form-grid"><Field label={t('category')}><select data-testid="ticket-category" value={f.category} onChange={e=>setF({...f,category:e.target.value})}>{['technical','sales'].map(v=><option value={v} key={v}>{t(v)}</option>)}</select></Field><Field label={t('priority')}><select data-testid="ticket-priority" value={f.priority} onChange={e=>setF({...f,priority:e.target.value})}>{['normal','high','urgent'].map(v=><option value={v} key={v}>{t(v)}</option>)}</select></Field></div>
    <Field label={t('description')}><textarea data-testid="ticket-description" rows={4} required minLength={5} value={f.description} onChange={e=>setF({...f,description:e.target.value})}/></Field>
    <Field label={language==='el'?'Συνημμένα':'Attachments'}><label className="support-upload"><Paperclip size={15}/><span>{files.length?files.map(file=>file.name).join(', '):(language==='el'?'Προσθήκη στιγμιότυπων, αρχείων καταγραφής ή αναφορών':'Add screenshots, logs or reports')}</span><input data-testid="ticket-attachments-input" type="file" accept={acceptedAttachments} multiple onChange={e=>setFiles(Array.from(e.target.files||[]))}/></label><small>{language==='el'?'PDF, εικόνες, CSV, TXT ή LOG · έως 20 MB ανά αρχείο':'PDF, images, CSV, TXT or LOG · up to 20 MB per file'}</small></Field>
    {f.category==='technical'&&<Notice>{t('entitlement_required')}</Notice>}
    <FormActions busy={busy} onClose={()=>setOpen(false)}/>
   </form>
  </Modal>
 </>;
}
