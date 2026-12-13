import React,{useRef,useState} from 'react';
import {Link,useLocation,useParams} from 'react-router-dom';
import {ArrowLeft,Clock3,Download,FileText,Headphones,LockKeyhole,Monitor,Paperclip,Send,ShieldCheck} from 'lucide-react';
import {toast} from 'sonner';
import {api,download,uploadFileWithProgress} from '../api';
import {useApp} from '../context';
import {privateFileIssue,SUPPORT_EXTENSIONS} from '../private-file-upload';
import {useResourceEffect} from '../hooks';
import {usePendingScanRefresh} from '../use-pending-scan-refresh';
import {Badge,Button,DateText,Field,FormActions,Notice,PageHeading} from '../components/Elements';
import '../support-attachments.css';
import '../components/support-sla.css';
import '../support-remote-shortcut.css';

export default function SupportTicketDetail(){
 const{id}=useParams();
 const{t,error,user,language}=useApp();
 const portal=useLocation().pathname.startsWith('/portal');
 const[d,setD]=useState<any>(null),[message,setMessage]=useState(''),[internal,setInternal]=useState(false),[busy,setBusy]=useState(false),[attachmentBusy,setAttachmentBusy]=useState(false),[uploadProgress,setUploadProgress]=useState({index:0,total:0,percent:0});
 const[technicians,setTechnicians]=useState<any[]>([]),[skillOptions,setSkillOptions]=useState<string[]>([]),[technicianId,setTechnicianId]=useState(''),[requiredSkills,setRequiredSkills]=useState<string[]>([]),[reason,setReason]=useState('');
 const canAssign=!portal&&user.permissions?.includes('support.assign');
 const load=()=>api(`/support/tickets/${id}`).then((row:any)=>{setD(row);setTechnicianId(row.assigned_user_id||'');setRequiredSkills(row.required_technician_skills||[]);}).catch(error);
 useResourceEffect(()=>{load();if(canAssign)api('/support/technicians').then((data:any)=>{setTechnicians(data.technicians||[]);setSkillOptions(data.skill_options||[]);}).catch(error);},[id,canAssign]);
 usePendingScanRefresh(Boolean(d?.attachments?.some((asset:any)=>asset.status==='quarantined'))&&!busy&&!attachmentBusy,()=>api(`/support/tickets/${id}`).then((row:any)=>{setD((current:any)=>current?.id===row.id?{...current,attachments:row.attachments}:current);}),id||'');
 const attachmentLock=useRef(false);
 if(!d)return <div className="page-loading"><span className="loader"/></div>;
 const candidates=technicians.filter(tech=>requiredSkills.every(skill=>(tech.technician_skills||[]).includes(skill)));
 const saveAssignment=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);try{await api(`/support/tickets/${id}/assign`,'POST',{assigned_user_id:technicianId||null,required_technician_skills:requiredSkills,reason});toast.success(t('saved'));await load();}catch(e){error(e);}finally{setBusy(false);}};
 const claim=async()=>{setBusy(true);try{await api(`/support/tickets/${id}/claim`,'POST');toast.success(t('saved'));await load();}catch(e){error(e);}finally{setBusy(false);}};
 const addAttachments=async(files:FileList|null)=>{if(!files?.length||attachmentLock.current)return;attachmentLock.current=true;setAttachmentBusy(true);let failures=0;try{for(const [index,file] of Array.from(files).entries()){setUploadProgress({index:index+1,total:files.length,percent:0});if(privateFileIssue(file,SUPPORT_EXTENSIONS)){failures++;continue;}try{await uploadFileWithProgress(`/support/tickets/${id}/attachments`,file,undefined,{},percent=>setUploadProgress({index:index+1,total:files.length,percent}));}catch{failures++;}}await load();if(failures)toast.error(language==='el'?`Αποτυχία μεταφόρτωσης ${failures} συνημμένων.`:`${failures} attachment${failures===1?'':'s'} could not be uploaded.`);else toast.success(language==='el'?'Τα συνημμένα μεταφορτώθηκαν':'Attachments uploaded');}finally{attachmentLock.current=false;setAttachmentBusy(false);setUploadProgress({index:0,total:0,percent:0});}}; return <>
  <Link className="back-link" data-testid="ticket-back" to={`${portal?'/portal':'/workspace'}/support`}><ArrowLeft size={16}/>{t('support')}</Link>
  <PageHeading title={d.subject} subtitle={`${d.ticket_no} · ${d.customer_name}`} action={<Badge value={d.status}/>}/>
  {!portal&&d.suggested_topic&&<p data-testid="ticket-suggested-topic">{language==='el'?'Προτεινόμενο θέμα':'Suggested topic'} · {[d.suggested_topic.topic,...d.suggested_topic.also].join(' / ')}{d.suggested_topic.specialist&&(language==='el'?' · Απαιτείται τεχνικός':' · Specialist review')}</p>}
  {!portal&&['resolved','closed'].includes(d.status)&&user.permissions?.includes('support.write')&&<ResolutionProposal key={d.id} ticket={d}/>}
  {portal&&!['resolved','closed'].includes(d.status)&&<section className="support-remote-shortcut" data-testid="support-remote-shortcut">
   <div className="support-remote-visual" aria-hidden="true"><Monitor size={22}/><span/><ShieldCheck size={22}/></div>
   <div><h2>{language==='el'?'Χρειάζεστε απομακρυσμένη βοήθεια;':'Need remote assistance?'}</h2>
    <p>{language==='el'?'Συνδέστε το αίτημα με τη συσκευή σας. Θα ελέγξετε την πρόσβαση και θα δώσετε ξεχωριστή συγκατάθεση πριν από οποιαδήποτε σύνδεση.':'Link this ticket to a registered remote device. You review the access scope and give separate consent before any connection.'}</p></div>
   <Link className="btn secondary" data-testid="support-start-remote" to={`/portal/remote?ticket_id=${encodeURIComponent(d.id)}`}>{language==='el'?'Αίτημα remote support':'Request remote support'}</Link>
  </section>}
  <div className="ticket-workspace">
   <section className="ticket-conversation">
    <div className="ticket-original"><span className="eyebrow">{t(d.category)}</span><p data-testid="ticket-description-text">{d.description}</p><small><DateText value={d.created_at}/></small></div>
    <section className="support-attachments" data-testid="support-attachments"><header><h2>{language==='el'?'Συνημμένα':'Attachments'}</h2><small>{language==='el'?'Οι λήψεις είναι διαθέσιμες μετά τον έλεγχο ασφαλείας.':'Files can be downloaded after the security scan.'}</small></header>{d.attachments?.map((a:any)=><div className="support-attachment-row" key={a.id} data-testid={`support-attachment-${a.id}`}><FileText size={17}/><div><strong>{a.original_filename}</strong><small>{Math.ceil(a.size/1024)} KB · <DateText value={a.created_at}/></small></div><Badge value={t(a.status)}/>{a.status==='quarantined'&&<small>{language==='el'?'Σε αναμονή ελέγχου ασφαλείας':'Awaiting security scan'}</small>}{a.status==='rejected'&&<small>{language==='el'?'Απορρίφθηκε από τον έλεγχο ασφαλείας':'Rejected by security scan'}</small>}{a.status==='clean'&&<button type="button" data-testid={`download-support-attachment-${a.id}`} aria-label={language==='el'?'Λήψη':'Download'} onClick={()=>download(`/support/attachments/${a.id}/download`,a.original_filename).catch(error)}><Download size={15}/></button>}</div>)}{user.permissions?.includes('support.write')&&d.status!=='closed'&&<label className="support-upload"><Paperclip size={15}/><span>{attachmentBusy?(`${language==='el'?'Μεταφόρτωση':'Uploading'} ${uploadProgress.index}/${uploadProgress.total} · ${uploadProgress.percent}%`):(language==='el'?'Προσθήκη στιγμιότυπων, αρχείων καταγραφής ή αναφορών':'Add screenshots, logs or reports')}</span><input data-testid="support-attachment-upload" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.log,.csv" multiple disabled={attachmentBusy} onChange={e=>{void addAttachments(e.target.files);e.target.value='';}}/></label>}{attachmentBusy&&<output role="status" aria-live="polite" data-testid="support-detail-upload-progress">{uploadProgress.index}/{uploadProgress.total} · {uploadProgress.percent}%</output>}</section>
    <div className="conversation-messages">{d.messages.map((m:any)=><div key={m.id} className={`message-bubble ${m.internal?'internal':''}`} data-testid={`ticket-message-${m.id}`}><div><strong>{m.author_name}</strong><small>{m.internal?t('internal_note'):t('customer_message')}</small></div><p>{m.body}</p><small><DateText value={m.created_at}/></small></div>)}</div>
    {d.status!=='closed'&&<form className="message-composer" onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api(`/support/tickets/${id}/messages`,'POST',{body:message,internal});setMessage('');await load();}catch(e){error(e);}finally{setBusy(false);}}}>{!portal&&<label className="checkbox-label"><input data-testid="ticket-internal-toggle" type="checkbox" checked={internal} onChange={e=>setInternal(e.target.checked)}/>{t('internal_note')}</label>}<textarea data-testid="ticket-reply" placeholder={t('message')} value={message} onChange={e=>setMessage(e.target.value)} required rows={3}/><Button disabled={busy} data-testid="ticket-send-reply">{t('send')}<Send size={16}/></Button></form>}
   </section>
   <aside className="ticket-context">
    {!portal&&d.registration&&d.customer_id&&user.permissions?.includes('tools.write')&&
     <Link className="btn secondary" to={'/workspace/customers/'+encodeURIComponent(d.customer_id)+'?section=tools&registration='+encodeURIComponent(d.id)}>
      {language==='el'?'Έλεγχος εγγραφής συσκευής':'Review device registration'}</Link>}
    {d.sla?.configured&&<section className="support-sla-summary" data-testid="support-ticket-sla"><Clock3 size={21}/><h2>{language==='el'?'Στόχοι υποστήριξης':'Support targets'}</h2>
     {[['first_response','first_response_due_at','first_response_state'],['resolution','resolution_due_at','resolution_state']].map(([label,due,state])=><div className="detail-line" key={label}><span>{language==='el'?(label==='resolution'?'Επίλυση':'Πρώτη απάντηση'):(label==='resolution'?'Resolution':'First response')}</span><div><DateText value={d.sla[due]}/><Badge value={language==='el'?({pending:'Σε αναμονή',met:'Εντός στόχου',breached:'Εκπρόθεσμη',paused:'Παύση'} as any)[d.sla[state]]:d.sla[state]}/></div></div>)}
     {d.sla.resolution_paused&&<small>{language==='el'?'Ο στόχος επίλυσης έχει παύσει όσο αναμένεται ο πελάτης.':'The resolution target is paused while waiting for the customer.'}</small>}
    </section>}
    <section><Headphones size={22}/><h2>{t('customer_details')}</h2><strong data-testid="ticket-customer-name">{d.customer_name}</strong><div className="detail-line"><span>{t('priority')}</span><span>{t(d.priority)}</span></div><div className="detail-line"><span>{t('tools')}</span><Badge value={d.eligible?'active':'inactive'}/></div>
     {!portal&&<><Field label={t('status')}><select data-testid="ticket-change-status" value={d.status} onChange={async e=>{try{await api(`/support/tickets/${id}`,'PATCH',{status:e.target.value,priority:d.priority});await load();toast.success(t('saved'));}catch(e){error(e);}}}>{['open','working','waiting','resolved','closed'].map(x=><option value={x} key={x}>{t('status.'+x)}</option>)}</select></Field>{user.roles?.includes('technician')&&(!d.assigned_user_id||d.assigned_user_id===user.id)&&<Button data-testid="ticket-claim" variant="secondary" disabled={busy||!d.required_technician_skills?.length} onClick={claim}>{t('assigned')}</Button>}{user.roles?.includes('technician')&&!d.required_technician_skills?.length&&<Notice>{language==='el'?'Απαιτείται ρύθμιση δεξιοτήτων και ανάθεση από υπεύθυνο.':'A manager must configure required skills and assign this request.'}</Notice>}</>}
    </section>
    {canAssign&&<section className="ticket-routing" data-testid="support-ticket-routing"><h2>{language==='el'?'Δεξιότητες και ανάθεση':'Skills and assignment'}</h2><p>{language==='el'?'Οι αναθέσεις με δεξιότητες περιορίζονται σε κατάλληλους τεχνικούς. Χωρίς δεξιότητες, απαιτείται αιτιολογημένη χειροκίνητη ανάθεση.':'Skill based assignments are limited to qualified technicians. Without configured skills, provide a reason for manual assignment.'}</p><form onSubmit={saveAssignment}><fieldset><legend>{language==='el'?'Απαιτούμενες δεξιότητες':'Required skills'}</legend>{skillOptions.length?skillOptions.map(skill=><label className="checkbox-label" key={skill}><input type="checkbox" data-testid={`ticket-required-skill-${skill}`} checked={requiredSkills.includes(skill)} onChange={e=>setRequiredSkills(e.target.checked?[...requiredSkills,skill]:requiredSkills.filter(item=>item!==skill))}/>{skill}</label>):<small>{language==='el'?'Δεν έχουν οριστεί δεξιότητες σε τεχνικούς.':'No technician skills have been configured yet.'}</small>}</fieldset><Field label={language==='el'?'Ανάθεση σε τεχνικό':'Assign technician'}><select data-testid="ticket-technician" value={technicianId} onChange={e=>setTechnicianId(e.target.value)}><option value="">{language==='el'?'Μη ανατεθειμένο':'Unassigned'}</option>{(requiredSkills.length?candidates:technicians).map(tech=><option key={tech.id} value={tech.id}>{tech.name}{tech.job_title?` · ${tech.job_title}`:''} · ${tech.workload_count||0}</option>)}</select></Field>{requiredSkills.length>0&&!candidates.length&&<Notice>{language==='el'?'Δεν υπάρχει τεχνικός με όλες τις δεξιότητες. Αποθηκεύστε τις απαιτήσεις χωρίς ανάθεση.':'No technician has every required skill. Save the requirements without assigning a technician.'}</Notice>}<Field label={language==='el'?'Αιτιολογία ανάθεσης':'Assignment reason'}><textarea data-testid="ticket-assignment-reason" required minLength={3} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field><FormActions busy={busy} onClose={()=>{setTechnicianId(d.assigned_user_id||'');setRequiredSkills(d.required_technician_skills||[]);setReason('');}}/></form></section>}
    <section className="remote-context"><Monitor size={25}/><h2>{t('remote_support')}</h2><p data-testid="remote-gate-explanation">{t('remote_unavailable')}</p><span className="locked-tag"><LockKeyhole size={13}/>{t('pending')}</span></section>
   </aside>
  </div>
 </>;
}

function ResolutionProposal({ticket}:{ticket:any}){
 const {language,error}=useApp(),el=language==='el';
 const [busy,setBusy]=useState(false),[done,setDone]=useState(false);
 const replies=ticket.messages.filter((m:any)=>m.staff_resolution_candidate&&!m.internal);
 if(!replies.length)return null;
 if(done)return <Notice>{el?'Το πρόχειρο στάλθηκε για έλεγχο.':'Draft saved for a separate reviewer in Knowledge.'}</Notice>;
 return <details className="garage-box" data-testid="resolution-proposal">
  <summary>{el?'Πρόταση λύσης για τη βάση γνώσεων':'Propose resolution for Knowledge'}</summary>
  <p>{el?'Γράψτε γενικές οδηγίες χωρίς στοιχεία πελάτη ή τεχνικές διαδικασίες.':'Write reusable guidance without customer data, identifiers or workshop procedures. The ticket conversation stays private.'}</p>
  <form onSubmit={async event=>{
   event.preventDefault();if(busy)return;
   const body=Object.fromEntries(new FormData(event.currentTarget).entries());
   setBusy(true);
   try{await api('/support/tickets/'+encodeURIComponent(ticket.id)+'/resolution-draft','POST',{...body,redacted:true});setDone(true);}
   catch(reason){error(reason);}finally{setBusy(false);}
  }}>
   <fieldset disabled={busy} className="form-grid">
    <Field label={el?'Απάντηση προσωπικού':'Staff resolution'}><select name="message_id" required defaultValue="">
     <option value="">—</option>{replies.map((m:any)=><option key={m.id} value={m.id}>{m.author_name} · {m.created_at?.slice(0,16)} · {m.body.slice(0,50)}</option>)}
    </select></Field>
    <Field label={el?'Γλώσσα':'Language'}><select name="language" defaultValue={language}><option value="en">English</option><option value="el">Ελληνικά</option></select></Field>
    <Field label={el?'Τίτλος':'Title'}><input required name="title" minLength={3} maxLength={180}/></Field>
    <Field label={el?'Γενική απάντηση':'General answer'}><textarea required name="guidance" minLength={20} maxLength={3000} rows={4}/></Field>
    <label><input required type="checkbox"/>{el?'Έχω αφαιρέσει όλα τα ιδιωτικά στοιχεία.':'I removed all private details.'}</label>
    <Button type="submit">{el?'Αποθήκευση για έλεγχο':'Save for review'}</Button>
   </fieldset>
  </form>
 </details>;
}
