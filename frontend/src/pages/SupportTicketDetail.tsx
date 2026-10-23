import React,{useState} from 'react';
import {Link,useLocation,useParams} from 'react-router-dom';
import {ArrowLeft,Headphones,LockKeyhole,Monitor,Send} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Field,FormActions,Notice,PageHeading} from '../components/Elements';

export default function SupportTicketDetail(){
 const{id}=useParams();
 const{t,error,user,language}=useApp();
 const portal=useLocation().pathname.startsWith('/portal');
 const[d,setD]=useState<any>(null),[message,setMessage]=useState(''),[internal,setInternal]=useState(false),[busy,setBusy]=useState(false);
 const[technicians,setTechnicians]=useState<any[]>([]),[skillOptions,setSkillOptions]=useState<string[]>([]),[technicianId,setTechnicianId]=useState(''),[requiredSkills,setRequiredSkills]=useState<string[]>([]),[reason,setReason]=useState('');
 const canAssign=!portal&&user.permissions?.includes('support.assign');
 const load=()=>api(`/support/tickets/${id}`).then((row:any)=>{setD(row);setTechnicianId(row.assigned_user_id||'');setRequiredSkills(row.required_technician_skills||[]);}).catch(error);
 useResourceEffect(()=>{load();if(canAssign)api('/support/technicians').then((data:any)=>{setTechnicians(data.technicians||[]);setSkillOptions(data.skill_options||[]);}).catch(error);},[id,canAssign]);
 if(!d)return <div className="page-loading"><span className="loader"/></div>;
 const candidates=technicians.filter(tech=>requiredSkills.every(skill=>(tech.technician_skills||[]).includes(skill)));
 const saveAssignment=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);try{await api(`/support/tickets/${id}/assign`,'POST',{assigned_user_id:technicianId||null,required_technician_skills:requiredSkills,reason});toast.success(t('saved'));await load();}catch(e){error(e);}finally{setBusy(false);}};
 const claim=async()=>{setBusy(true);try{await api(`/support/tickets/${id}/claim`,'POST');toast.success(t('saved'));await load();}catch(e){error(e);}finally{setBusy(false);}};
 return <>
  <Link className="back-link" data-testid="ticket-back" to={`${portal?'/portal':'/workspace'}/support`}><ArrowLeft size={16}/>{t('support')}</Link>
  <PageHeading title={d.subject} subtitle={`${d.ticket_no} · ${d.customer_name}`} action={<Badge value={d.status}/>}/>
  <div className="ticket-workspace">
   <section className="ticket-conversation">
    <div className="ticket-original"><span className="eyebrow">{t(d.category)}</span><p data-testid="ticket-description-text">{d.description}</p><small><DateText value={d.created_at}/></small></div>
    <div className="conversation-messages">{d.messages.map((m:any)=><div key={m.id} className={`message-bubble ${m.internal?'internal':''}`} data-testid={`ticket-message-${m.id}`}><div><strong>{m.author_name}</strong><small>{m.internal?t('internal_note'):t('customer_message')}</small></div><p>{m.body}</p><small><DateText value={m.created_at}/></small></div>)}</div>
    {d.status!=='closed'&&<form className="message-composer" onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api(`/support/tickets/${id}/messages`,'POST',{body:message,internal});setMessage('');await load();}catch(e){error(e);}finally{setBusy(false);}}}>{!portal&&<label className="checkbox-label"><input data-testid="ticket-internal-toggle" type="checkbox" checked={internal} onChange={e=>setInternal(e.target.checked)}/>{t('internal_note')}</label>}<textarea data-testid="ticket-reply" placeholder={t('message')} value={message} onChange={e=>setMessage(e.target.value)} required rows={3}/><Button disabled={busy} data-testid="ticket-send-reply">{t('send')}<Send size={16}/></Button></form>}
   </section>
   <aside className="ticket-context">
    <section><Headphones size={22}/><h2>{t('customer_details')}</h2><strong data-testid="ticket-customer-name">{d.customer_name}</strong><div className="detail-line"><span>{t('priority')}</span><span>{t(d.priority)}</span></div><div className="detail-line"><span>{t('tools')}</span><Badge value={d.eligible?'active':'inactive'}/></div>
     {!portal&&<><Field label={t('status')}><select data-testid="ticket-change-status" value={d.status} onChange={async e=>{try{await api(`/support/tickets/${id}`,'PATCH',{status:e.target.value,priority:d.priority});await load();toast.success(t('saved'));}catch(e){error(e);}}}>{['open','working','waiting','resolved','closed'].map(x=><option value={x} key={x}>{t('status.'+x)}</option>)}</select></Field>{user.roles?.includes('technician')&&(!d.assigned_user_id||d.assigned_user_id===user.id)&&<Button data-testid="ticket-claim" variant="secondary" disabled={busy||!d.required_technician_skills?.length} onClick={claim}>{t('assigned')}</Button>}{user.roles?.includes('technician')&&!d.required_technician_skills?.length&&<Notice>{language==='el'?'Απαιτείται ρύθμιση δεξιοτήτων και ανάθεση από υπεύθυνο.':'A manager must configure required skills and assign this request.'}</Notice>}</>}
    </section>
    {canAssign&&<section className="ticket-routing" data-testid="support-ticket-routing"><h2>{language==='el'?'Δεξιότητες και ανάθεση':'Skills and assignment'}</h2><p>{language==='el'?'Οι αναθέσεις με δεξιότητες περιορίζονται σε κατάλληλους τεχνικούς. Χωρίς δεξιότητες, απαιτείται αιτιολογημένη χειροκίνητη ανάθεση.':'Skill based assignments are limited to qualified technicians. Without configured skills, provide a reason for manual assignment.'}</p><form onSubmit={saveAssignment}><fieldset><legend>{language==='el'?'Απαιτούμενες δεξιότητες':'Required skills'}</legend>{skillOptions.length?skillOptions.map(skill=><label className="checkbox-label" key={skill}><input type="checkbox" data-testid={`ticket-required-skill-${skill}`} checked={requiredSkills.includes(skill)} onChange={e=>setRequiredSkills(e.target.checked?[...requiredSkills,skill]:requiredSkills.filter(item=>item!==skill))}/>{skill}</label>):<small>{language==='el'?'Δεν έχουν οριστεί δεξιότητες σε τεχνικούς.':'No technician skills have been configured yet.'}</small>}</fieldset><Field label={language==='el'?'Ανάθεση σε τεχνικό':'Assign technician'}><select data-testid="ticket-technician" value={technicianId} onChange={e=>setTechnicianId(e.target.value)}><option value="">{language==='el'?'Μη ανατεθειμένο':'Unassigned'}</option>{(requiredSkills.length?candidates:technicians).map(tech=><option key={tech.id} value={tech.id}>{tech.name}{tech.job_title?` · ${tech.job_title}`:''} · ${tech.workload_count||0}</option>)}</select></Field>{requiredSkills.length>0&&!candidates.length&&<Notice>{language==='el'?'Δεν υπάρχει τεχνικός με όλες τις δεξιότητες. Αποθηκεύστε τις απαιτήσεις χωρίς ανάθεση.':'No technician has every required skill. Save the requirements without assigning a technician.'}</Notice>}<Field label={language==='el'?'Αιτιολογία ανάθεσης':'Assignment reason'}><textarea data-testid="ticket-assignment-reason" required minLength={3} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field><FormActions busy={busy} onClose={()=>{setTechnicianId(d.assigned_user_id||'');setRequiredSkills(d.required_technician_skills||[]);setReason('');}}/></form></section>}
    <section className="remote-context"><Monitor size={25}/><h2>{t('remote_support')}</h2><p data-testid="remote-gate-explanation">{t('remote_unavailable')}</p><span className="locked-tag"><LockKeyhole size={13}/>{t('pending')}</span></section>
   </aside>
  </div>
 </>;
}
