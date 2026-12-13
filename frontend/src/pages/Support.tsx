import React,{useRef,useState} from 'react';
import {Link,useLocation,useNavigate} from 'react-router-dom';
import ServiceOverview from '../components/ServiceOverview';
import {Plus,ArrowUpRight,Paperclip} from 'lucide-react';
import {toast} from 'sonner';
import {api,uploadFile} from '../api';
import {SUPPORT_EXTENSIONS,privateFileIssue,uploadPrivateBatch} from '../private-file-upload';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {DeviceRequests,SupportDevicePicker} from '../components/support/SupportDevicePicker';
import './SupportRequest.css';
import {canRequestSupport} from '../support-access';
import SupportRoutingRules from '../components/SupportRoutingRules';
import SupportSLAPolicy from '../components/SupportSLAPolicy';
import SupportSLAReport from '../components/SupportSLAReport';
import SupportTicketNotifications from '../components/SupportTicketNotifications';
import InboundSupportInbox from '../components/support/InboundSupportInbox';
import {PageHeading,Button,Field,FormActions,Badge,Empty,SearchInput,DateText,Notice} from '../components/Elements';

const newForm=()=>({vehicle_id:'',tool_id:'',subject:'',description:'',category:'technical',priority:'normal'});
const acceptedAttachments='.pdf,.png,.jpg,.jpeg,.webp,.txt,.log,.csv';

export default function Support(){
 const {user}=useApp();
 const location=useLocation();
 return <SupportPage key={JSON.stringify([user.id,location.pathname,location.key])}/>;
}

function SupportPage(){
 const{t,user,error,language}=useApp();
 const location=useLocation(),navigate=useNavigate();
 const portal=location.pathname.startsWith('/portal'),creating=location.pathname.replace(/\/$/,'')==='/portal/support/new';
 const canRequest=portal&&canRequestSupport(user);
 const el=language==='el',tr=(en:string,gr:string)=>el?gr:en;
 const[accounts,setAccounts]=useState<any[]|null>(null),[cid,setCid]=useState('');
 const[coverage,setCoverage]=useState<any>(null),[refresh,setRefresh]=useState(0),[failed,setFailed]=useState(false);
 const requestKey=useRef('');
 const origin=location.state as {cid?:string;toolId?:string;vehicleId?:string;fromDevices?:boolean;deviceTab?:string;renewal?:{id:string;kind:string}}|null;
 const initialSelection=useRef(origin);
 const returnPath=origin?.fromDevices?'/portal/tools':'/portal/support';
 const returnState=origin?.fromDevices?{deviceAccount:cid||origin.cid,deviceTab:origin.deviceTab}:undefined;
 const [coverageRetry,setCoverageRetry]=useState(0);
 const resetRequest=()=>{setF(newForm());setCoverage(null);setFiles([]);setVehicles([]);setTools([]);requestKey.current='';};
 const[rows,setRows]=useState<any[]>([]),[vehicles,setVehicles]=useState<any[]>([]),[tools,setTools]=useState<any[]>([]);
 const[busy,setBusy]=useState(false),[optionsBusy,setOptionsBusy]=useState(false),[search,setSearch]=useState(''),[f,setF]=useState<any>(newForm()),[files,setFiles]=useState<File[]>([]);
 const[createdTicketId,setCreatedTicketId]=useState(''),[attachmentProgress,setAttachmentProgress]=useState('');
 const submitLock=useRef(false);
 const [status,setStatus]=useState('');
 const [queueState,setQueueState]=useState<'loading'|'ready'|'failed'>('loading');
 const [reload,setReload]=useState(0);
 useResourceEffect(()=>{
  if(creating)return;
  let live=true;
  setQueueState('loading');
  api<any[]>('/support/tickets').then(data=>{if(live){setRows(data);setQueueState('ready');}})
   .catch(reason=>{if(live){setQueueState('failed');error(reason);}});
  return()=>{live=false;};
 },[creating,user.id,reload]);
 useResourceEffect(()=>{
  if(!creating||!canRequest)return;
  let live=true;
  setFailed(false);setAccounts(null);
  api<any[]>('/support/request-accounts').then(values=>{
   if(!live)return;
   const preferred=cid||initialSelection.current?.cid;
   const next=preferred?values.find(a=>a.id===preferred)?.id:values[0]?.id;
   if(!next){initialSelection.current=null;resetRequest();}
   setAccounts(values);setCid(next||'');
  }).catch(()=>{if(live)setFailed(true);});
  return()=>{live=false;};
 },[creating,canRequest,user.id,refresh]);
 useResourceEffect(()=>{
  if(!creating||!cid||!accounts?.some(a=>a.id===cid))return;
  let live=true;setOptionsBusy(true);setTools([]);setVehicles([]);
  api('/support/ticket-options?customer_id='+encodeURIComponent(cid)).then(data=>{
   if(!live)return;
   setTools(data.tools||[]);setVehicles(data.vehicles||[]);
   const requested=initialSelection.current;
   if(!requested||requested.cid!==cid)return;
   if(requested.toolId&&!requested.renewal&&data.tools?.some((tool:any)=>tool.id===requested.toolId))
    setF((previous:any)=>({...previous,tool_id:requested.toolId!}));
   if(requested.vehicleId&&data.vehicles?.some((v:any)=>v.id===requested.vehicleId))
    setF((previous:any)=>({...previous,vehicle_id:requested.vehicleId!}));
   if(requested.renewal){
    const ref=requested.renewal;
    const params=new URLSearchParams({customer_id:cid,days:'90',kind:ref.kind,record:ref.id});
    return api('/portal/licence-renewals?'+params).then(list=>{
     if(!live)return;
     initialSelection.current=null;
     const row=list.items?.find((item:any)=>item.id===ref.id&&item.kind===ref.kind);
     if(!row){toast.error(tr('Reopen the licence to check renewal availability.','Ελέγξτε τη διαθεσιμότητα ανανέωσης.'));return;}
     const subject=tr('Licence renewal','Ανανέωση άδειας')+' · '+row.name;
     const device=data.tools?.find((tool:any)=>tool.id===row.tool_id);
     const label=[row.tool_name,row.serial_hint].filter(Boolean).join(' · ');
     const estimate=row.estimate?' · '+tr('Estimate','Εκτίμηση')+' '+(row.estimate.amount_minor/100).toFixed(2)+' '+row.estimate.currency:'';
     setF({...newForm(),category:'sales',tool_id:device?.id||'',subject:subject.slice(0,200),
      description:tr('Please send a renewal quote for ','Ζητώ προσφορά ανανέωσης για ')+row.name+' ('+row.ends_at.slice(0,10)+') · '+row.id+(label?' · '+label:'')+estimate});
    });
   }
   initialSelection.current=null;
  }).catch(()=>{if(live)setFailed(true);}).finally(()=>{if(live)setOptionsBusy(false);});
  return()=>{live=false;};
 },[creating,cid,accounts]);
 useResourceEffect(()=>{
  if(!creating||!cid||!accounts||!f.tool_id||f.category!=='technical'||createdTicketId)return;
  let live=true;
  setCoverage(null);
  api('/support/tool-coverage?'+new URLSearchParams({customer_id:cid,tool_id:f.tool_id})).then(value=>{
   if(live)setCoverage(value);
  }).catch(()=>{if(live)setCoverage({state:'error'});});
  return()=>{live=false;};
 },[creating,cid,f.tool_id,f.category,coverageRetry,accounts,createdTicketId]);
 const cancel=()=>origin?.fromDevices?navigate(returnPath,{state:returnState}):navigate(returnPath);
 const ready=!!cid&&!!accounts&&!failed&&!optionsBusy&&(f.category==='sales'||(!!f.tool_id&&coverage?.state==='active'));
 const changeTool=(id:string)=>{setF((current:any)=>({...newForm(),tool_id:id,vehicle_id:current.vehicle_id}));setCoverage(null);setFiles([]);requestKey.current='';};
 const terms=search.toLowerCase().trim().split(/\s+/).filter(Boolean);
 const visible=rows.filter(row=>{
  if(status&&row.status!==status)return false;
  const text=[row.subject,row.ticket_no,row.customer_name,row.suggested_topic?.topic].filter(Boolean).join(' ').toLowerCase();
  return terms.every(term=>text.includes(term));
 });
 const attachmentStatus=(count:number)=>language==='el'?count+' συνημμένα μεταφορτώθηκαν':count+' attachment'+(count===1?'':'s')+' uploaded';
 const submitTicket=async()=>{
  if(submitLock.current||!ready||!canRequest)return;
  const invalid=files.find(file=>privateFileIssue(file,SUPPORT_EXTENSIONS));
  if(invalid){
   toast.error(language==='el'?'Επιλέξτε PDF, JPG, PNG, WebP, TXT, CSV ή LOG έως 20 MB.':'Choose PDF, JPG, PNG, WebP, TXT, CSV or LOG files up to 20 MB each.');
   return;
  }
  submitLock.current=true;setBusy(true);
  try{
   let ticketId=createdTicketId;
   if(!ticketId){
    if(!requestKey.current)requestKey.current=crypto.randomUUID();
    const ticket:any=await api('/support/tickets','POST',{...f,customer_id:cid,vehicle_id:f.vehicle_id||null,tool_id:f.tool_id||null},{'Idempotency-Key':requestKey.current});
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

     return;
    }
   }
   setFiles([]);setCreatedTicketId('');setAttachmentProgress('');navigate('/portal/support/'+ticketId,{replace:true});
  }catch(e:any){if(e.code==='ENTITLEMENT_REQUIRED'){setCoverage(null);setCoverageRetry(r=>r+1);}error(e);}
  finally{submitLock.current=false;setBusy(false);setAttachmentProgress('');}
 };
 const slaLabel=(state:string)=>language==='el'?({pending:'Σε αναμονή',met:'Εντός στόχου',breached:'Εκπρόθεσμη',paused:'Παύση'} as any)[state]||state:state;
 return <>
  {!creating&&<><PageHeading title={t('support')} subtitle={portal?undefined:t('support_subtitle')} action={canRequest&&<Button data-testid="new-ticket-button" onClick={()=>navigate('/portal/support/new')}><Plus size={17}/>{tr('Request support','Αίτημα υποστήριξης')}</Button>}/>
  {portal&&<ServiceOverview kind="support" language={language} canCreate={canRequest}/>}
  {portal&&(user?.roles||[]).some((r:string)=>['customer','dealer'].includes(r))&&<SupportTicketNotifications/>}
  {queueState==='loading'?<p role="status">{t('loading')}</p>:queueState==='failed'?
   <Notice>{tr('Could not load requests.','Δεν φορτώθηκαν τα αιτήματα.')}
    <Button type="button" onClick={()=>setReload(n=>n+1)}>{tr('Retry','Επανάληψη')}</Button></Notice>:
   rows.length?<><div className="table-toolbar support-ticket-filters">
    <SearchInput value={search} onChange={setSearch} placeholder={t('search')}/>
    <select aria-label={t('status')} data-testid="ticket-status-filter" value={status} onChange={event=>setStatus(event.target.value)}>
     <option value="">{tr('All statuses','Όλες οι καταστάσεις')}</option>
     {[['open',tr('Open','Ανοιχτό')],['working',tr('In progress','Σε εξέλιξη')],['waiting',tr('Waiting','Σε αναμονή')],
       ['resolved',tr('Resolved','Επιλύθηκε')],['closed',tr('Closed','Κλειστό')]].map(([key,title])=><option key={key} value={key}>{title}</option>)}
    </select>
    <span role="status" data-testid="ticket-count">{visible.length} / {rows.length} {t('support')}</span>
    {(search||status)&&<Button type="button" data-testid="reset-ticket-filters" variant="secondary small"
     onClick={()=>{setSearch('');setStatus('');}}>{tr('Clear filters','Καθαρισμός φίλτρων')}</Button>}
   </div>
   {!visible.length?<Notice>{tr('No requests match these filters.','Δεν υπάρχουν αιτήματα με αυτά τα φίλτρα.')}</Notice>:
   portal?<div className="service-list">{visible.map(row=>
    <article key={row.id} className="service-ticket" data-testid={'ticket-row-'+row.id}>
     <header><span className="mono">{row.ticket_no}</span><Badge value={row.status}/></header>
     <h3><Link data-testid={'open-ticket-'+row.id} to={'/portal/support/'+row.id}>
      {row.subject}<ArrowUpRight size={18} aria-hidden="true"/>
     </Link></h3>
     <p>{row.customer_name}</p>
     {row.sla?.configured&&<p data-testid={'ticket-sla-'+row.id}>
      {tr('First reply','Πρώτη απάντηση')} · {slaLabel(row.sla.first_response_state)}<br/>
      {tr('Resolution','Επίλυση')} · {slaLabel(row.sla.resolution_state)}
     </p>}
     <footer><span className={'priority priority-'+row.priority}>{t(row.priority)}</span><DateText value={row.created_at}/></footer>
    </article>
   )}</div>:
   <div className="table-wrap"><table><thead><tr>{['reference','subject','customer','priority','status','sla','date','actions'].map(key=><th key={key}>{key==='sla'?'SLA':t(key)}</th>)}</tr></thead><tbody>{visible.map(row=><tr key={row.id} data-testid={'ticket-row-'+row.id}><td><span className="mono">{row.ticket_no}</span></td><td><Link data-testid={'open-ticket-'+row.id} className="text-link" to={(portal?'/portal':'/workspace')+'/support/'+row.id}>{row.subject}</Link>{!portal&&row.suggested_topic&&<small> · {row.suggested_topic.topic}</small>}</td><td>{row.customer_name}</td><td><span className={'priority priority-'+row.priority}>{t(row.priority)}</span></td><td><Badge value={row.status}/></td><td>{row.sla?.configured?<span className={'support-sla-state support-sla-'+row.sla.first_response_state} data-testid={'ticket-sla-'+row.id}>{slaLabel(row.sla.first_response_state)} · {slaLabel(row.sla.resolution_state)}</span>:'—'}</td><td><DateText value={row.created_at}/></td><td><ArrowUpRight size={16}/></td></tr>)}</tbody></table></div>}</>:portal?<Notice>{tr('No support requests yet. Your requests and replies will appear here.','Δεν υπάρχουν αιτήματα ακόμη. Τα αιτήματα και οι απαντήσεις θα εμφανιστούν εδώ.')}</Notice>:<Empty/>}
  {!portal&&user.permissions?.includes('support.assign')&&<><InboundSupportInbox/><SupportSLAReport/><SupportRoutingRules/><SupportSLAPolicy/></>}
  </>}
  {creating&&<section className="support-request-page">
   <Link className="text-link" to={returnPath} state={returnState}>← {origin?.fromDevices?tr('My devices and licences','Οι συσκευές και οι άδειές μου'):t('support')}</Link>
   <PageHeading title={tr('Request support','Αίτημα υποστήριξης')} subtitle={tr('Choose the registered tool you need help with.','Επιλέξτε το καταχωρημένο εργαλείο σας.')}/>
   {!canRequest||accounts?.length===0?<Notice>{tr('No account allows you to submit support requests. Ask your administrator for Support read and write access.','Ζητήστε από τον διαχειριστή δικαιώματα ανάγνωσης και υποβολής αιτημάτων.')}</Notice>
   :failed?<Notice>{tr('Could not load your account or tools.','Δεν φορτώθηκαν τα στοιχεία σας.')} <Button onClick={()=>setRefresh(r=>r+1)}>{tr('Retry','Επανάληψη')}</Button></Notice>
   :!accounts?<p role="status">{t('loading')}</p>:<>
   <fieldset disabled={busy||!!createdTicketId}>
    {!cid&&<Notice>{tr('That account is unavailable. Choose an account to start a new request.','Ο λογαριασμός δεν είναι διαθέσιμος. Επιλέξτε λογαριασμό για νέο αίτημα.')}</Notice>}
    {accounts.length>1||!cid?<Field label={t('customer')}><select data-testid="ticket-account" value={cid}
     onChange={event=>{initialSelection.current=null;resetRequest();setCid(event.target.value);}}>
     {!cid&&<option value="" disabled>{tr('Choose account','Επιλέξτε λογαριασμό')}</option>}
     {accounts.map(a=><option key={a.id} value={a.id}>{a.business_name||a.name||a.id}</option>)}
    </select></Field>:<strong>{accounts[0].business_name||accounts[0].name||accounts[0].id}</strong>}
    <Field label={t('category')}><select data-testid="ticket-category" disabled={!cid||optionsBusy} value={f.category} onChange={event=>{changeTool('');setF({...newForm(),category:event.target.value});}}>{['technical','sales'].map(value=><option value={value} key={value}>{t(value)}</option>)}</select></Field>
    {f.category==='technical'&&<SupportDevicePicker key={cid} tools={tools} value={f.tool_id} busy={optionsBusy} onChange={changeTool}/>}
   </fieldset>
   {cid&&f.category==='technical'&&<div role="status" aria-live="polite">
    {!optionsBusy&&!tools.length&&<Notice>{tr('No eligible tools are registered. Ask our team to link your device.','Δεν υπάρχουν διαθέσιμα εργαλεία. Ζητήστε σύνδεση συσκευής.')}</Notice>}
    {f.tool_id&&(!coverage?<p>{tr('Checking support licence…','Έλεγχος άδειας υποστήριξης…')}</p>:<Notice>
     {coverage.state==='active'?tr('Support active until ','Υποστήριξη έως ')+new Date(coverage.ends_at).toLocaleDateString(el?'el-GR':'en-GB'):
      coverage.state==='expired'?tr('Your support licence for this device has expired. Please renew it.','Η άδεια υποστήριξης της συσκευής έληξε. Ανανεώστε την.'):
      coverage.state==='scheduled'?tr('Support starts on ','Η υποστήριξη αρχίζει στις ')+new Date(coverage.starts_at).toLocaleDateString(el?'el-GR':'en-GB'):
      coverage.state==='suspended'?tr('Support for this device is suspended. Contact our team.','Η υποστήριξη της συσκευής έχει ανασταλεί. Επικοινωνήστε μαζί μας.'):
      coverage.state==='missing'?tr('You do not have a support licence for this device.','Δεν έχετε άδεια υποστήριξης για αυτή τη συσκευή.'):
      tr('Could not check this licence.','Ο έλεγχος απέτυχε.')}
     {['expired','missing'].includes(coverage.state)&&<Button data-testid="device-licence-enquiry" variant="secondary small" onClick={()=>{
      const selected=tools.find(tool=>tool.id===f.tool_id);
      if(!selected)return;
      const title=coverage.state==='expired'?tr('Support licence renewal','Ανανέωση άδειας υποστήριξης'):tr('Support licence enquiry','Πληροφορίες άδειας υποστήριξης');
      setF({...newForm(),category:'sales',tool_id:selected.id,subject:(title+' · '+selected.name).slice(0,200),
        description:[title,selected.brand,selected.name,selected.serial_hint].filter(Boolean).join(' · ')});
      setCoverage(null);requestKey.current='';
     }}>{coverage.state==='expired'?tr('Request a renewal quote','Ζητήστε προσφορά ανανέωσης'):tr('Ask for a licence quote','Ζητήστε προσφορά άδειας')}</Button>}
     {!ready&&<Button variant="secondary small" onClick={()=>setCoverageRetry(r=>r+1)}>{tr('Check again','Νέος έλεγχος')}</Button>}
    </Notice>)}
    {!ready&&<Link className="text-link" to="/portal/assistant">{coverage?.state==='expired'?tr('Ask about renewal','Ζητήστε ανανέωση'):tr('Talk to the RTEQ team','Μιλήστε με την ομάδα RTEQ')}</Link>}
   </div>}
   {f.category==='technical'&&f.tool_id&&!createdTicketId&&coverage?.open_requests?.length>0&&
    <DeviceRequests rows={coverage.open_requests} more={coverage.more_open_requests}/>}
   {ready&&<form onSubmit={event=>{event.preventDefault();void submitTicket();}}>
    <h2>{f.category==='sales'?t('sales'):tr('2. Describe the issue','2. Περιγράψτε το πρόβλημα')}</h2>
    {createdTicketId&&<Notice><span data-testid="support-ticket-created-note">{language==='el'?'Το αίτημα έχει δημιουργηθεί. Ελέγξτε πρώτα τα συνημμένα στο αίτημα πριν ξαναδοκιμάσετε, για να αποφύγετε διπλά αρχεία.':'The request has been created. Check its attachment list before retrying: a network error may occur after the server saves a file.'}</span> <Link className="text-link" to={'/portal/support/'+createdTicketId}>{language==='el'?'Άνοιγμα αιτήματος':'Open saved request'}</Link></Notice>}
    {busy&&attachmentProgress&&<output role="status" aria-live="polite" data-testid="support-create-attachment-progress">{attachmentProgress}</output>}
    <fieldset disabled={busy||!!createdTicketId}>
    <div className="form-grid"><Field label={t('vehicle')}><select data-testid="ticket-vehicle" disabled={optionsBusy||!vehicles.length} value={f.vehicle_id} onChange={e=>setF({...f,vehicle_id:e.target.value})}><option value="">{optionsBusy?t('loading'):t('none')}</option>{vehicles.map(vehicle=><option key={vehicle.id} value={vehicle.id}>{[vehicle.year,vehicle.make,vehicle.model,vehicle.engine].filter(Boolean).join(' ')}</option>)}</select></Field><Field label={t('priority')}><select data-testid="ticket-priority" value={f.priority} onChange={e=>setF({...f,priority:e.target.value})}>{['normal','high','urgent'].map(value=><option value={value} key={value}>{t(value)}</option>)}</select></Field></div>
    <Field label={t('subject')}><input data-testid="ticket-subject" required minLength={3} maxLength={200} value={f.subject} onChange={e=>setF({...f,subject:e.target.value})}/></Field>
    <Field label={t('description')}><textarea data-testid="ticket-description" rows={4} required minLength={5} maxLength={5000} value={f.description} onChange={e=>setF({...f,description:e.target.value})}/></Field>
    <Field label={language==='el'?'Συνημμένα':'Attachments'}><label className="support-upload"><Paperclip size={15}/><span>{files.length?files.map(file=>file.name).join(', '):(language==='el'?'Προσθήκη στιγμιότυπων, αρχείων καταγραφής ή αναφορών':'Add screenshots, logs or reports')}</span><input data-testid="ticket-attachments-input" type="file" accept={acceptedAttachments} multiple disabled={busy||!!createdTicketId} onChange={e=>setFiles(Array.from(e.target.files||[]))}/></label><small>{language==='el'?'PDF, εικόνες, CSV, TXT ή LOG · έως 20 MB ανά αρχείο':'PDF, images, CSV, TXT or LOG · up to 20 MB per file'}</small></Field>
    </fieldset>
    <FormActions busy={busy} onClose={cancel}/>
   </form>}
   </>}
  </section>}
 </>;
}
