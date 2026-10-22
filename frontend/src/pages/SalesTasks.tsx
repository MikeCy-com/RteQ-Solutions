import React,{useState} from 'react';
import {Check,Clock3,Plus,Search,UserRound} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,DateText,Empty,Field,Modal} from '../components/Elements';

const blank=(owner:string)=>({title:'',description:'',due_at:'',priority:'normal',opportunity_id:'',owner_user_id:owner});

export default function SalesTasks({onChanged=()=>{}}:{onChanged?:()=>void}){
 const{user,language,error}=useApp();
 const t=(en:string,el:string)=>language==='el'?el:en;
 const[filter,setFilter]=useState('open'),[query,setQuery]=useState(''),[refresh,setRefresh]=useState(0);
 const[data,setData]=useState<any>(null),[opportunities,setOpportunities]=useState<any[]>([]),[owners,setOwners]=useState<any[]>([]);
 const[editor,setEditor]=useState<any>(null),[busy,setBusy]=useState(false);
 const canAssign=user.permissions.includes('sales.opportunities.assign');
 const opportunityOwner=(id:string)=>opportunities.find((op:any)=>op.id===id)?.owner_user_id;
 const reload=()=>setRefresh(v=>v+1);

 useResourceEffect(()=>{
  const p=new URLSearchParams({status:filter==='overdue'?'open':filter});
  if(filter==='overdue')p.set('overdue_only','true');
  if(query.trim())p.set('q',query.trim());
  api('/sales/tasks?'+p).then(setData).catch(error);
  api('/sales/opportunities').then(setOpportunities).catch(error);
  if(canAssign)api('/sales/owners').then(setOwners).catch(error);
 },[filter,query,refresh]);

 const save=async(e:React.FormEvent<HTMLFormElement>)=>{
  e.preventDefault();if(!editor)return;setBusy(true);
  const payload:any={title:editor.title,description:editor.description||'',due_at:editor.due_at||null,priority:editor.priority};
  if(editor.id)payload.revision=editor.revision;
  else payload.opportunity_id=editor.opportunity_id||null;
  if(canAssign)payload.owner_user_id=editor.owner_user_id||user.id;
  try{
   await api(editor.id?`/sales/tasks/${editor.id}`:'/sales/tasks',editor.id?'PUT':'POST',payload);
   toast.success(t('Task saved.','Η εργασία αποθηκεύτηκε.'));setEditor(null);reload();onChanged();
  }catch(e){error(e);}finally{setBusy(false);}
 };

 const complete=async(task:any)=>{
  setBusy(true);
  try{await api(`/sales/tasks/${task.id}`,'PUT',{revision:task.revision,status:task.status==='completed'?'open':'completed'});reload();onChanged();}
  catch(e){error(e);}finally{setBusy(false);}
 };

 const tasks=data?.items||[];
 return <section className="sales-task-section" data-testid="sales-tasks">
  <div className="c360-section-top">
   <div><h2>{t('Tasks & follow-ups','Εργασίες και επόμενες ενέργειες')}</h2><p>{t('Keep owner-assigned follow-ups visible and close them with an audit trail.','Παρακολουθήστε τις ανατεθειμένες ενέργειες και ολοκληρώστε τις με ιστορικό ελέγχου.')}</p></div>
   <Button data-testid="sales-task-create" onClick={()=>setEditor(blank(user.id))}><Plus size={15}/>{t('New task','Νέα εργασία')}</Button>
  </div>
  <div className="sales-task-toolbar">
   <label className="sales-search"><Search size={16}/><input data-testid="sales-task-search" aria-label={t('Search tasks','Αναζήτηση εργασιών')} placeholder={t('Task, company or opportunity','Εργασία, εταιρεία ή ευκαιρία')} value={query} onChange={e=>setQuery(e.target.value)}/></label>
   <select data-testid="sales-task-filter" aria-label={t('Filter tasks','Φιλτράρισμα εργασιών')} value={filter} onChange={e=>setFilter(e.target.value)}><option value="open">{t('Open','Ανοιχτές')}</option><option value="overdue">{t('Overdue','Εκπρόθεσμες')}</option><option value="completed">{t('Completed','Ολοκληρωμένες')}</option><option value="all">{t('All tasks','Όλες οι εργασίες')}</option></select>
  </div>
  {!data?<p>…</p>:tasks.length?<div className="sales-task-list">{tasks.map((task:any)=><article className={`sales-task-card ${task.status==='completed'?'completed':''}`} key={task.id} data-testid={`sales-task-${task.id}`}>
   <div className="sales-task-check" aria-hidden="true">{task.status==='completed'?<Check size={16}/>:<span/>}</div>
   <div className="sales-task-main"><strong>{task.title}</strong>{task.description&&<p>{task.description}</p>}<div className="sales-task-meta">{task.due_at&&<span className={task.status==='open'&&task.due_at<new Date().toISOString().slice(0,10)?'overdue':''}><Clock3 size={13}/><DateText value={task.due_at}/></span>}{task.opportunity_title&&<span>{task.company_name} · {task.opportunity_title}</span>}{canAssign&&<span><UserRound size={13}/>{task.owner_name||task.owner_user_id}</span>}<span className={`sales-task-priority ${task.priority}`}>{task.priority}</span></div></div>
   <Button variant="secondary small" data-testid={`sales-task-edit-${task.id}`} onClick={()=>setEditor({...task,due_at:task.due_at||'',owner_user_id:opportunityOwner(task.opportunity_id)||task.owner_user_id})}>{t('Edit','Επεξεργασία')}</Button>
   <Button variant="secondary small" disabled={busy} data-testid={`sales-task-complete-${task.id}`} onClick={()=>complete(task)}>{task.status==='completed'?t('Reopen','Άνοιγμα'):t('Complete','Ολοκληρώθηκε')}</Button>
  </article>)}</div>:<Empty title={filter==='completed'?t('No completed tasks','Δεν υπάρχουν ολοκληρωμένες εργασίες'):t('No open tasks','Δεν υπάρχουν ανοιχτές εργασίες')} detail={t('Create a follow-up to keep the opportunity moving.','Δημιουργήστε μια ενέργεια παρακολούθησης για να προχωρήσει η ευκαιρία.')} action={<Button onClick={()=>setEditor(blank(user.id))}><Plus size={15}/>{t('New task','Νέα εργασία')}</Button>}/>}
  {editor&&<Modal open onClose={()=>setEditor(null)} title={editor.id?t('Edit task','Επεξεργασία εργασίας'):t('New follow-up task','Νέα εργασία παρακολούθησης')}><form className="sales-form" onSubmit={save} data-testid="sales-task-form">
   <Field label={t('Task','Εργασία')}><input required minLength={3} maxLength={200} value={editor.title} onChange={e=>setEditor({...editor,title:e.target.value})} data-testid="sales-task-title"/></Field>
   <Field label={t('Details','Λεπτομέρειες')}><textarea maxLength={3000} value={editor.description||''} onChange={e=>setEditor({...editor,description:e.target.value})} data-testid="sales-task-description"/></Field>
   <div className="sales-form-grid"><Field label={t('Due date','Ημερομηνία λήξης')}><input type="date" value={editor.due_at||''} onChange={e=>setEditor({...editor,due_at:e.target.value})} data-testid="sales-task-due-date"/></Field><Field label={t('Priority','Προτεραιότητα')}><select value={editor.priority||'normal'} onChange={e=>setEditor({...editor,priority:e.target.value})} data-testid="sales-task-priority"><option value="low">{t('Low','Χαμηλή')}</option><option value="normal">{t('Normal','Κανονική')}</option><option value="high">{t('High','Υψηλή')}</option></select></Field></div>
   {!editor.id&&<Field label={t('Linked opportunity (optional)','Συνδεδεμένη ευκαιρία (προαιρετικά)')}><select value={editor.opportunity_id||''} onChange={e=>setEditor({...editor,opportunity_id:e.target.value,owner_user_id:canAssign?(opportunityOwner(e.target.value)||user.id):editor.owner_user_id})} data-testid="sales-task-opportunity"><option value="">{t('No linked opportunity','Χωρίς συνδεδεμένη ευκαιρία')}</option>{opportunities.map((op:any)=><option key={op.id} value={op.id}>{op.company_name} · {op.title}</option>)}</select></Field>}
   {canAssign&&<Field label={t('Task owner','Υπεύθυνος εργασίας')}><select value={editor.owner_user_id||user.id} onChange={e=>setEditor({...editor,owner_user_id:e.target.value})} data-testid="sales-task-owner">{owners.map((owner:any)=><option key={owner.id} value={owner.id}>{owner.name||owner.id}</option>)}</select></Field>}
   <div className="form-actions"><Button type="button" variant="secondary" onClick={()=>setEditor(null)}>{t('Cancel','Ακύρωση')}</Button><Button type="submit" disabled={busy}>{t('Save task','Αποθήκευση εργασίας')}</Button></div>
  </form></Modal>}
 </section>;
}
