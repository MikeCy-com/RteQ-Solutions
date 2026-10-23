import React,{useState} from 'react';
import {AlertTriangle,RefreshCw,RotateCcw} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,Empty,Field,FormActions,Modal,Notice} from './Elements';
import './ai-outbox-review.css';

type FailedEvent={id:string;kind:string;created_at?:string;failed_at?:string;attempts:number;last_failure_code:string;manual_retry_count:number;manual_retry_limit:number;retryable:boolean};

export default function AiOutboxReview(){
 const{error,language}=useApp();
 const[rows,setRows]=useState<FailedEvent[]>([]),[selected,setSelected]=useState<FailedEvent|null>(null);
 const[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false);
 const el=language==='el';
 const copy=el?{
  title:'Αποτυχημένα συμβάντα AI',subtitle:'Συμβάντα που εξάντλησαν τις αυτόματες προσπάθειες επεξεργασίας.',
  notice:'Η επανάληψη θέτει ξανά σε ουρά μόνο τον καταναλωτή AI. Δεν εκτελεί πληρωμές ή λογιστικές εγγραφές.',
  kind:'Τύπος συμβάντος',failed:'Αποτυχία',attempts:'Προσπάθειες',issue:'Κωδικός σφάλματος',actions:'Ενέργειες',retry:'Επανάληψη',
  retryCount:'Χειροκίνητες επαναλήψεις',limitReached:'Εξαντλήθηκε το όριο επαναλήψεων',
  empty:'Δεν υπάρχουν αποτυχημένα συμβάντα AI',emptyDetail:'Τα συμβάντα που εξαντλούν τις αυτόματες προσπάθειες θα εμφανίζονται εδώ.',
  confirm:'Επανάληψη συμβάντος AI',confirmText:'Το συμβάν θα επιστρέψει στην ουρά με νέο κύκλο προσπαθειών.',reason:'Αιτιολογία επανάληψης',queued:'Η επανάληψη προστέθηκε στην ουρά',
 }:{
  title:'Failed AI events',subtitle:'Events that exhausted automatic processing attempts.',
  notice:'Retry requeues only the AI consumer. It does not execute payments or accounting postings.',
  kind:'Event type',failed:'Failed',attempts:'Attempts',issue:'Failure code',actions:'Actions',retry:'Retry',
  retryCount:'Manual retries',limitReached:'Retry limit reached',
  empty:'No failed AI events',emptyDetail:'Events that exhaust automatic attempts will appear here.',
  confirm:'Retry AI event',confirmText:'The event will return to the queue with a fresh retry cycle.',reason:'Retry reason',queued:'Retry queued',
 };
 const load=async()=>{setLoading(true);try{setRows(await api('/admin/ai-outbox/dead-letters?limit=100'));}catch(e){error(e);}finally{setLoading(false);}};
 useResourceEffect(()=>{load();},[]);
 const time=(value?:string)=>value?new Date(value).toLocaleString(el?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short'}):'—';
 const close=()=>{if(busy)return;setSelected(null);setReason('');};
 const submit=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setBusy(true);try{
  await api(`/admin/ai-outbox/dead-letters/${encodeURIComponent(selected.id)}/retry`,'POST',{reason});
  toast.success(copy.queued);setSelected(null);setReason('');await load();
 }catch(err){error(err);}finally{setBusy(false);}};
 return <section className="ai-outbox-review" data-testid="ai-outbox-review">
  <div className="ai-outbox-heading"><div><span className="ai-outbox-icon"><AlertTriangle size={18}/></span><div><h2>{copy.title}</h2><p>{copy.subtitle}</p></div></div>
   <Button variant="secondary small" data-testid="ai-outbox-refresh" disabled={loading} onClick={load}><RefreshCw size={15}/>{el?'Ανανέωση':'Refresh'}</Button>
  </div>
  <Notice>{copy.notice}</Notice>
  {rows.length?<div className="table-wrap ai-outbox-table"><table><thead><tr>{[copy.kind,copy.failed,copy.attempts,copy.issue,copy.actions].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} data-testid={`ai-outbox-event-${row.id}`}>
   <td><strong>{row.kind}</strong><small className="ai-outbox-id">{row.id}</small></td><td>{time(row.failed_at)}</td><td>{row.attempts}<small>{copy.retryCount}: {row.manual_retry_count}/{row.manual_retry_limit}</small></td><td><code>{row.last_failure_code}</code></td>
   <td>{row.retryable?<Button variant="secondary small" data-testid={`ai-outbox-retry-${row.id}`} onClick={()=>{setSelected(row);setReason('');}}><RotateCcw size={14}/>{copy.retry}</Button>:<span className="ai-outbox-limit">{copy.limitReached}</span>}</td>
  </tr>)}</tbody></table></div>:<Empty title={loading?(el?'Φόρτωση…':'Loading…'):copy.empty} detail={copy.emptyDetail}/>}
  <Modal open={!!selected} onClose={close} title={copy.confirm} description={copy.confirmText}><form onSubmit={submit}>
   <Field label={copy.reason}><textarea data-testid="ai-outbox-retry-reason" value={reason} minLength={8} maxLength={500} required onChange={e=>setReason(e.target.value)}/></Field>
   <FormActions busy={busy} onClose={close}/>
  </form></Modal>
 </section>;
}
