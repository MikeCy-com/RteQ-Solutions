import React,{useState} from 'react';
import {Mail,RefreshCw,RotateCcw} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {canManuallyRetryEmailJob} from './email-outbox-state';
import {Button,Empty,Field,FormActions,Modal,Notice} from './Elements';
import './email-outbox.css';

type DeliveryJob={id:string;kind:string;state:string;attempts:number;manual_retry_count:number;manual_retry_limit:number;retryable:boolean;created_at:string;updated_at?:string;sent_at?:string;next_attempt_at?:string;last_error?:string};

export default function EmailOutbox(){
 const{t,error,language}=useApp();
 const[filter,setFilter]=useState('dead'),[rows,setRows]=useState<DeliveryJob[]>([]),[smtpReady,setSmtpReady]=useState(false);
 const[selected,setSelected]=useState<DeliveryJob|null>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false);
 const load=async()=>{setLoading(true);try{const params=new URLSearchParams({limit:'100'});if(filter!=='all')params.set('state',filter);const result=await api(`/admin/email-outbox?${params.toString()}`);setRows(result.items||[]);setSmtpReady(!!result.smtp_configured);}catch(e){error(e);}finally{setLoading(false);}};
 useResourceEffect(()=>{load();},[filter]);
 const closeRetry=()=>{if(busy)return;setSelected(null);setReason('');};
 const submitRetry=async(e:React.FormEvent)=>{e.preventDefault();if(!selected)return;setBusy(true);try{await api(`/admin/email-outbox/${encodeURIComponent(selected.id)}/retry`,'POST',{reason});toast.success(t('email_outbox_retry_queued'));setSelected(null);setReason('');await load();}catch(e){error(e);}finally{setBusy(false);}};
 const time=(value?:string)=>value?new Date(value).toLocaleString(language==='el'?'el-GR':'en-GB',{dateStyle:'medium',timeStyle:'short'}):'—';
 return <section className="email-outbox" data-testid="email-outbox">
  <div className="email-outbox-heading"><div><span className="email-outbox-icon"><Mail size={18}/></span><div><h2>{t('email_outbox')}</h2><p>{t('email_outbox_subtitle')}</p></div></div><Button variant="secondary small" data-testid="email-outbox-refresh" disabled={loading} onClick={load}><RefreshCw size={15}/>{t('refresh')}</Button></div>
  {!smtpReady&&<Notice>{t('email_outbox_unconfigured')}</Notice>}
  <Notice>{t('email_outbox_duplicate_warning')}</Notice>
  <div className="email-outbox-toolbar"><label htmlFor="email-outbox-filter">{t('email_outbox_filter')}</label><select id="email-outbox-filter" data-testid="email-outbox-filter" value={filter} onChange={e=>setFilter(e.target.value)}>{['dead','retry','pending','sending','sent','expired','cancelled','all'].map(state=><option key={state} value={state}>{t(state==='all'?'all':`email_state_${state}`)}</option>)}</select><span>{rows.length} {t('email_outbox_jobs').toLowerCase()}</span></div>
  {rows.length?<div className="table-wrap email-outbox-table"><table><thead><tr>{['email_outbox_kind','status','email_outbox_attempts','email_outbox_last_error','email_outbox_created','email_outbox_next_attempt','actions'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(job=><tr key={job.id} data-testid={`email-outbox-job-${job.id}`}><td>{t(`email_kind_${job.kind}`)}</td><td><span className={`badge status-${job.state}`}><span/>{t(`email_state_${job.state}`)}</span><small className="email-outbox-retry-count">{job.manual_retry_count||0}/{job.kind==='notification'?(job.manual_retry_limit||3):0} {t('email_outbox_manual_retries')}</small></td><td>{job.attempts||0}</td><td>{job.last_error||'—'}</td><td>{time(job.created_at)}</td><td>{time(job.next_attempt_at)}</td><td>{canManuallyRetryEmailJob(job,smtpReady)?<Button variant="secondary small" data-testid={`email-outbox-retry-${job.id}`} onClick={()=>{setSelected(job);setReason('');}}><RotateCcw size={14}/>{t('email_outbox_retry')}</Button>:job.state==='dead'&&job.kind!=='notification'?<span className="email-outbox-muted">{t('email_outbox_reissue_link')}</span>:'—'}</td></tr>)}</tbody></table></div>:<Empty title={t(loading?'loading':'email_outbox_empty')} detail={t('email_outbox_empty_detail')}/>}
  <Modal open={!!selected} onClose={closeRetry} title={t('email_outbox_retry')} description={t('email_outbox_retry_confirm')}><form onSubmit={submitRetry}><Field label={t('email_outbox_retry_reason')}><textarea data-testid="email-outbox-retry-reason" value={reason} minLength={8} maxLength={500} required onChange={e=>setReason(e.target.value)}/></Field><FormActions busy={busy} onClose={closeRetry}/></form></Modal>
 </section>;
}
