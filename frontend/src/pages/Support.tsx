import React,{useRef,useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {Plus,ArrowUpRight,Paperclip} from 'lucide-react';
import {toast} from 'sonner';
import {api,uploadFile} from '../api';
import {SUPPORT_EXTENSIONS,privateFileIssue,uploadPrivateBatch} from '../private-file-upload';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import SupportRoutingRules from '../components/SupportRoutingRules';
import SupportSLAPolicy from '../components/SupportSLAPolicy';
import SupportSLAReport from '../components/SupportSLAReport';
import SupportTicketNotifications from '../components/SupportTicketNotifications';
import InboundSupportInbox from '../components/support/InboundSupportInbox';
import {PageHeading,Button,Modal,Field,FormActions,Badge,Empty,SearchInput,DateText,Notice} from '../components/Elements';

const newForm=()=>({vehicle_id:'',tool_id:'',subject:'',description:'',category:'technical',priority:'normal'});
const acceptedAttachments='.pdf,.png,.jpg,.jpeg,.webp,.txt,.log,.csv';

export default function Support(){
 const{t,user,error,language}=useApp();
 const portal=useLocation().pathname.startsWith('/portal');
 const canRequest=portal&&user.permissions?.includes('support.write');
 const[rows,setRows]=useState<any[]>([]),[vehicles,setVehicles]=useState<any[]>([]),[tools,setTools]=useState<any[]>([]);
 const[open,setOpen]=useState(false),[busy,setBusy]=useState(false),[optionsBusy,setOptionsBusy]=useState(false),[search,setSearch]=useState(''),[f,setF]=useState<any>(newForm()),[files,setFiles]=useState<File[]>([]);
 const[createdTicketId,setCreatedTicketId]=useState(''),[attachmentProgress,setAttachmentProgress]=useState('');
 const submitLock=useRef(false);
 const load=()=>api('/support/tickets').then(setRows).catch(error);
 useResourceEffect(()=>{load();},[portal,user.id]);
 const loadOptions=async()=>{
  setOptionsBusy(true);
  try{const data:any=await api('/support/ticket-options');setVehicles(data.vehicles||[]);setTools(data.tools||[]);}
  catch(e){setVehicles([]);setTools([]);error(e);}
  finally{setOptionsBusy(false);}
 };
 const beginCreate=()=>{setF(newForm());setFiles([]);setCreatedTicketId('');setAttachmentProgress('');setOpen(true);void loadOptions();};
 const visible=rows.filter(x=>(x.subject+x.ticket_no+x.customer_name).toLowerCase().includes(search.toLowerCase()));
 const attachmentStatus=(count:number)=>language==='el'?count+' συνημμένα μεταφορτώθηκαν':count+' attachment'+(count===1?'':'s')+' uploaded';
 const submitTicket=async()=>{
  if(submitLock.current)return;
  const invalid=files.find(file=>privateFileIssue(file,SUPPORT_EXTENSIONS));
  if(invalid){
   toast.error(language==='el'?'Επιλέξτε PDF, JPG, PNG, WebP, TXT, CSV ή LOG έως 20 MB.':'Choose PDF, JPG, PNG, WebP, TXT, CSV or LOG files up to 20 MB each.');
   return;
  }
  submitLock.current=true;setBusy(true);
  try{
   let ticketId=createdTicketId;
   if(!ticketId){
    const ticket:any=await api('/support/tickets','POST',{...f,vehicle_id:f.vehicle_id||null,tool_id:f.tool_id||null});
    ticketId=ticket.id;setCreatedTicketId(ticketId);
    toast.success(t('created'));
   }
   if(files.length){
    const result=await uploadPrivateBatch(files,
     (file,onProgress)=>uploadFile('/support/tickets/'+ticketId+'/attachments',file,undefined,{}, {onProgress}),
     (index,total,percent)=>setAttachmentProgress(index+'/'+total+' · '+percent+'%'));
    setFiles(result.failed);
    if(result.uploaded)toast.success(attachmentStatus(result.uploaded));
    if(result.failed.length){
     toast.error(language==='el'?'Το αίτημα αποθηκεύτηκε· '+result.failed.length+' συνημμένα χρειάζονται έλεγχο. Ελέγξτε το αίτημα πριν από επανάληψη.':'Request saved; '+result.failed.length+' attachment(s) need checking. Open the saved request before retrying.');
     await load();
     return;
    }
   }
   setOpen(false);setFiles([]);setCreatedTicketId('');setAttachmentProgress('');await load();
  }catch(e){error(e);}
  finally{submitLock.current=false;setBusy(false);setAttachmentProgress('');}
 };
 const slaLabel=(state:string)=>language==='el'?({pending:'Σε αναμονή',met:'Εντός στόχου',breached:'Εκπρόθεσμη',paused:'Παύση'} as any)[state]||state:state;
 return <>
  <PageHeading title={t('support')} subtitle={t('support_subtitle')} action={canRequest&&<Button data-testid="new-ticket-button" onClick={beginCreate}><Plus size={17}/>{t('new_ticket')}</Button>}/>
  {portal&&(user?.roles||[]).some((r:string)=>['customer','dealer'].includes(r))&&<SupportTicketNotifications/>}
  {visible.length?<><div className="table-toolbar"><SearchInput value={search} onChange={setSearch} placeholder={t('search')}/><span data-testid="ticket-count">{rows.length} {t('support')}</span></div><div className="table-wrap"><table><thead><tr>{['reference','subject','customer','priority','status','sla','date','actions'].map(key=><th key={key}>{key==='sla'?'SLA':t(key)}</th>)}</tr></thead><tbody>{visible.map(row=><tr key={row.id} data-testid={'ticket-row-'+row.id}><td><span className="mono">{row.ticket_no}</span></td><td><Link data-testid={'open-ticket-'+row.id} className="text-link" to={(portal?'/portal':'/workspace')+'/support/'+row.id}>{row.subject}</Link></td><td>{row.customer_name}</td><td><span className={'priority priority-'+row.priority}>{t(row.priority)}</span></td><td><Badge value={row.status}/></td><td>{row.sla?.configured?<span className={'support-sla-state support-sla-'+row.sla.first_response_state} data-testid={'ticket-sla-'+row.id}>{slaLabel(row.sla.first_response_state)} · {slaLabel(row.sla.resolution_state)}</span>:'—'}</td><td><DateText value={row.created_at}/></td><td><ArrowUpRight size={16}/></td></tr>)}</tbody></table></div></>:<Empty/>}
  {!portal&&user.permissions?.includes('support.assign')&&<><InboundSupportInbox/><SupportSLAReport/><SupportRoutingRules/><SupportSLAPolicy/></>}
  {canRequest&&<Modal open={open} onClose={()=>{if(!busy)setOpen(false);}} title={t('new_ticket')}>
   <form onSubmit={e=>{e.preventDefault();void submitTicket();}}>
    {createdTicketId&&<Notice><span data-testid="support-ticket-created-note">{language==='el'?'Το αίτημα έχει δημιουργηθεί. Ελέγξτε πρώτα τα συνημμένα στο αίτημα πριν ξαναδοκιμάσετε, για να αποφύγετε διπλά αρχεία.':'The request has been created. Check its attachment list before retrying: a network error may occur after the server saves a file.'}</span> <Link className="text-link" to={'/portal/support/'+createdTicketId}>{language==='el'?'Άνοιγμα αιτήματος':'Open saved request'}</Link></Notice>}
    {busy&&attachmentProgress&&<output role="status" aria-live="polite" data-testid="support-create-attachment-progress">{attachmentProgress}</output>}
    <div className="form-grid"><Field label={t('vehicle')}><select data-testid="ticket-vehicle" disabled={optionsBusy||!vehicles.length} value={f.vehicle_id} onChange={e=>setF({...f,vehicle_id:e.target.value})}><option value="">{optionsBusy?t('loading'):t('none')}</option>{vehicles.map(vehicle=><option key={vehicle.id} value={vehicle.id}>{[vehicle.year,vehicle.make,vehicle.model,vehicle.engine].filter(Boolean).join(' ')}</option>)}</select></Field><Field label={t('tools')}><select data-testid="ticket-tool" disabled={optionsBusy||!tools.length} value={f.tool_id} onChange={e=>setF({...f,tool_id:e.target.value})}><option value="">{optionsBusy?t('loading'):t('none')}</option>{tools.map(tool=><option key={tool.id} value={tool.id}>{[tool.name,tool.brand,tool.sku].filter(Boolean).join(' · ')}</option>)}</select></Field></div>
    <Field label={t('subject')}><input data-testid="ticket-subject" required minLength={3} value={f.subject} onChange={e=>setF({...f,subject:e.target.value})}/></Field>
    <div className="form-grid"><Field label={t('category')}><select data-testid="ticket-category" value={f.category} onChange={e=>setF({...f,category:e.target.value})}>{['technical','sales'].map(value=><option value={value} key={value}>{t(value)}</option>)}</select></Field><Field label={t('priority')}><select data-testid="ticket-priority" value={f.priority} onChange={e=>setF({...f,priority:e.target.value})}>{['normal','high','urgent'].map(value=><option value={value} key={value}>{t(value)}</option>)}</select></Field></div>
    <Field label={t('description')}><textarea data-testid="ticket-description" rows={4} required minLength={5} value={f.description} onChange={e=>setF({...f,description:e.target.value})}/></Field>
    <Field label={language==='el'?'Συνημμένα':'Attachments'}><label className="support-upload"><Paperclip size={15}/><span>{files.length?files.map(file=>file.name).join(', '):(language==='el'?'Προσθήκη στιγμιότυπων, αρχείων καταγραφής ή αναφορών':'Add screenshots, logs or reports')}</span><input data-testid="ticket-attachments-input" type="file" accept={acceptedAttachments} multiple disabled={busy||!!createdTicketId} onChange={e=>setFiles(Array.from(e.target.files||[]))}/></label><small>{language==='el'?'PDF, εικόνες, CSV, TXT ή LOG · έως 20 MB ανά αρχείο':'PDF, images, CSV, TXT or LOG · up to 20 MB per file'}</small></Field>
    {f.category==='technical'&&<Notice>{t('entitlement_required')}</Notice>}
    <FormActions busy={busy} onClose={()=>{if(!busy)setOpen(false);}}/>
   </form>
  </Modal>}
 </>;
}
