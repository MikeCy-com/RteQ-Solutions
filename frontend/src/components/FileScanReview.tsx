import React,{useState} from 'react';
import {FileWarning,RefreshCw,RotateCcw} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {usePendingScanRefresh} from '../use-pending-scan-refresh';
import {Button,Empty,Field,FormActions,Modal,Notice} from './Elements';
import './file-scan-review.css';

type FailedScan={id:string;asset_id:string;asset_kind?:string;failed_at?:string;attempts:number;last_error_code:string;manual_retry_count:number;manual_retry_limit:number;retryable:boolean};
type ScanSummary={scanner_ready:boolean;backlog:number;expired_leases:number;oldest_queued_at?:string|null;states:Record<string,number>};

export default function FileScanReview(){
 const{error,language}=useApp();const el=language==='el';
 const[rows,setRows]=useState<FailedScan[]>([]),[summary,setSummary]=useState<ScanSummary|null>(null);
 const scannerReady=!!summary?.scanner_ready;
 const[selected,setSelected]=useState<FailedScan|null>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false);
 const copy=el?{
  title:'Αποτυχημένοι έλεγχοι αρχείων',subtitle:'Οι αποτυχίες παραμένουν σε καραντίνα μέχρι να ολοκληρωθεί καθαρός έλεγχος.',
  scanner:'Η υπηρεσία ελέγχου αρχείων δεν είναι διαθέσιμη. Τα αρχεία παραμένουν σε καραντίνα.',refresh:'Ανανέωση',kind:'Αναγνωριστικό αρχείου',failed:'Αποτυχία',attempts:'Προσπάθειες',issue:'Κωδικός σφάλματος',actions:'Ενέργειες',retry:'Επανάληψη',
  retryCount:'Χειροκίνητες επαναλήψεις',limitReached:'Εξαντλήθηκε το όριο επαναλήψεων',empty:'Δεν υπάρχουν αποτυχημένοι έλεγχοι',emptyDetail:'Οι έλεγχοι που εξαντλούν τις αυτόματες προσπάθειες θα εμφανίζονται εδώ.',
  confirm:'Επανάληψη ελέγχου αρχείου',confirmText:'Το αρχείο θα παραμείνει σε καραντίνα μέχρι ο σαρωτής να επιβεβαιώσει καθαρό αποτέλεσμα.',reason:'Αιτιολογία επανάληψης',queued:'Η επανάληψη προστέθηκε στην ουρά',
  queue:'Ενεργές εργασίες ελέγχου',processing:'Σε επεξεργασία',failedCount:'Αποτυχίες',complete:'Ολοκληρωμένοι έλεγχοι',expired:'Ληγμένες δεσμεύσεις',oldest:'Παλαιότερη εργασία',assetType:'Τύπος αρχείου',
 }:{
  title:'Failed file scans',subtitle:'Failed jobs remain quarantined until a clean scan completes.',
  scanner:'The file-scanning service is unavailable. Files remain quarantined.',refresh:'Refresh',kind:'Asset ID',failed:'Failed',attempts:'Attempts',issue:'Failure code',actions:'Actions',retry:'Retry',
  retryCount:'Manual retries',limitReached:'Retry limit reached',empty:'No failed file scans',emptyDetail:'Jobs that exhaust automatic attempts will appear here.',
  confirm:'Retry file scan',confirmText:'The asset remains quarantined until the scanner confirms a clean result.',reason:'Retry reason',queued:'Retry queued',
  queue:'Active scan jobs',processing:'Processing',failedCount:'Failed',complete:'Completed scans',expired:'Expired leases',oldest:'Oldest queued job',assetType:'File type',
 };
 const load=async()=>{setLoading(true);try{const [items,health]=await Promise.all([api('/admin/file-scan-jobs/dead-letters?limit=100'),api('/admin/file-scan-jobs/summary')]);setRows(items);setSummary(health);}catch(e){error(e);}finally{setLoading(false);}};
 useResourceEffect(()=>{load();},[]);
 usePendingScanRefresh(Boolean(summary?.backlog),load,'admin-file-scan-queue');
 const time=(value?:string)=>value?new Date(value).toLocaleString(el?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short'}):'—';
 const close=()=>{if(busy)return;setSelected(null);setReason('');};
 const submit=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setBusy(true);try{
  await api(`/admin/file-scan-jobs/dead-letters/${encodeURIComponent(selected.id)}/retry`,'POST',{reason});
  toast.success(copy.queued);setSelected(null);setReason('');await load();
 }catch(err){error(err);}finally{setBusy(false);}};
 return <section className="file-scan-review" data-testid="file-scan-review">
  <div className="file-scan-heading"><div><span className="file-scan-icon"><FileWarning size={18}/></span><div><h2>{copy.title}</h2><p>{copy.subtitle}</p></div></div>
   <Button variant="secondary small" data-testid="file-scan-refresh" disabled={loading} onClick={load}><RefreshCw size={15}/>{copy.refresh}</Button>
  </div>
  {summary&&<div className="file-scan-summary" data-testid="file-scan-queue-summary">
   <div><strong>{copy.queue}</strong><span data-testid="file-scan-backlog">{summary.backlog}</span></div>
   <div><strong>{copy.processing}</strong><span>{summary.states.processing||0}</span></div>
   <div><strong>{copy.failedCount}</strong><span>{summary.states.failed||0}</span></div>
   <div><strong>{copy.complete}</strong><span>{summary.states.processed||0}</span></div>
   <div><strong>{copy.expired}</strong><span>{summary.expired_leases}</span></div>
   <div><strong>{copy.oldest}</strong><span>{time(summary.oldest_queued_at||undefined)}</span></div>
  </div>}
  {summary&&!scannerReady&&<Notice>{copy.scanner}</Notice>}
  {!!summary?.expired_leases&&<Notice>{el?'Υπάρχουν εργασίες με ληγμένη δέσμευση. Ο διαθέσιμος σαρωτής θα επιχειρήσει την ασφαλή ανάκτησή τους.':'Some scan jobs have expired worker leases. A healthy scanner worker will attempt safe recovery.'}</Notice>}
  {rows.length?<div className="table-wrap file-scan-table"><table><thead><tr>{[copy.kind,copy.assetType,copy.failed,copy.attempts,copy.issue,copy.actions].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} data-testid={`failed-file-scan-${row.id}`}>
   <td><code>{row.asset_id}</code></td><td>{row.asset_kind||'file_asset'}</td><td>{time(row.failed_at)}</td><td>{row.attempts}<small>{copy.retryCount}: {row.manual_retry_count}/{row.manual_retry_limit}</small></td><td><code>{row.last_error_code}</code></td>
   <td>{row.retryable?<Button variant="secondary small" data-testid={`retry-file-scan-${row.id}`} disabled={!scannerReady} onClick={()=>{setSelected(row);setReason('');}}><RotateCcw size={14}/>{copy.retry}</Button>:<span className="file-scan-limit">{copy.limitReached}</span>}</td>
  </tr>)}</tbody></table></div>:<Empty title={loading?(el?'Φόρτωση…':'Loading…'):copy.empty} detail={copy.emptyDetail}/>}
  <Modal open={!!selected} onClose={close} title={copy.confirm} description={copy.confirmText}><form onSubmit={submit}>
   <Field label={copy.reason}><textarea data-testid="file-scan-retry-reason" value={reason} minLength={8} maxLength={500} required onChange={e=>setReason(e.target.value)}/></Field>
   <FormActions busy={busy} onClose={close}/>
  </form></Modal>
 </section>;
}
