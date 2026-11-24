import React,{useRef,useState} from 'react';
import {Link,useParams} from 'react-router-dom';
import {ArrowLeft,Download,FileText,Upload,ShieldCheck} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api,download,uploadFile} from '../api';
import {TUNING_FILE_EXTENSIONS,privateFileIssue} from '../private-file-upload';
import {useResourceEffect} from '../hooks';
import {usePendingScanRefresh} from '../use-pending-scan-refresh';
import {PageHeading,Button,Modal,Field,FormActions,Badge,DateText,Notice} from '../components/Elements';
import FileOrderAnswers from '../components/FileOrderAnswers';
import FileOrderTimeline from '../components/FileOrderTimeline';
import FileOrderFitment from '../components/FileOrderFitment';
import FileOrderConversation from '../components/FileOrderConversation';
import FileOrderRevisionChecklist from '../components/FileOrderRevisionChecklist';
import FileOrderRevisionRequest from '../components/FileOrderRevisionRequest';
import {categoryForFileAsset,defaultFileAssetCategory,fileCategoriesForRole,isReturnFileAsset} from '../file-asset-categories';
import '../tuning-order.css';

export default function TuningOrderDetail(){
 const{id}=useParams();const{t,error,local,user,language}=useApp();
 const[data,setData]=useState<any>(null),[busy,setBusy]=useState(false),[uploadProgress,setUploadProgress]=useState(0),[role,setRole]=useState('output'),[assetCategory,setAssetCategory]=useState('return_file'),[uploadItemId,setUploadItemId]=useState(''),[action,setAction]=useState<any>(null),[workflowAction,setWorkflowAction]=useState(''),[workflowReason,setWorkflowReason]=useState(''),[customerMessage,setCustomerMessage]=useState(''),[assetId,setAssetId]=useState(''),[reason,setReason]=useState(''),[revisionChecklist,setRevisionChecklist]=useState('');
 const uploadLock=useRef(false);
 const load=()=>{setData(null);return api(`/file-orders/${id}`).then(setData).catch(error);};
 useResourceEffect(()=>{setRole('output');setAssetCategory('return_file');setUploadItemId('');load();},[id]);
 usePendingScanRefresh(Boolean(data?.assets?.some((asset:any)=>asset.status==='quarantined')),
  ()=>api(`/file-orders/${id}`).then(setData),String(id));
 const perform=async()=>{if(!action)return;setBusy(true);try{
  if(action.type==='submit')await api(`/file-orders/${id}/fulfil`,'POST',{item_id:action.item.id,asset_id:assetId,note:reason});
  else await api(`/file-orders/${id}/items/${action.item.id}/quality-review`,'POST',{action:action.type,reason,
   checklist:action.type==='request_revision'?revisionChecklist.split(/\r?\n/).map((item:string)=>item.trim()).filter(Boolean):[]});
  setAction(null);setReason('');setAssetId('');setRevisionChecklist('');await load();toast.success(t('saved'));
 }catch(e){error(e);}finally{setBusy(false);}};
 const performWorkflow=async(e:React.FormEvent)=>{e.preventDefault();if(!workflowAction)return;setBusy(true);try{
  const payload:any={reason:workflowReason};
  if(workflowAction==='hold'||workflowAction==='resume')payload.customer_message=customerMessage;
  const endpoint=workflowAction==='resolve'?'resolve-escalation':workflowAction;
  await api(`/file-orders/${id}/${endpoint}`,'POST',payload);
  setWorkflowAction('');setWorkflowReason('');setCustomerMessage('');await load();toast.success(t('saved'));
 }catch(e){error(e);}finally{setBusy(false);}};
 const upload=async(e:React.ChangeEvent<HTMLInputElement>)=>{
  const input=e.currentTarget,file=input.files?.[0];
  if(!file||uploadLock.current)return;
  input.value='';
  const isSupportFile=(role==='input'&&['supporting_attachment','diagnostic_report'].includes(assetCategory));
  if(privateFileIssue(file,TUNING_FILE_EXTENSIONS)||
     isSupportFile&&/\.(bin|ori|mod)$/i.test(file.name)){
   toast.error(language==='el'?'Μη επιτρεπτός τύπος αρχείου ή υπέρβαση του ορίου 20 MB.':'Unsupported file type or 20 MB file limit exceeded.');return;
  }
  if(role==='output'&&!uploadItemId){
   toast.error(language==='el'?'Επιλέξτε αντικείμενο υπηρεσίας πριν τη μεταφόρτωση.':'Choose a service item before uploading a return file.');return;
  }
  uploadLock.current=true;setBusy(true);setUploadProgress(0);
  try{
   await uploadFile(`/file-orders/${id}/upload`,file,role,
    role==='output'?{item_id:uploadItemId,category:assetCategory}:{category:assetCategory},
    {onProgress:setUploadProgress});
   await load();
   toast.success(language==='el'?'Το αρχείο υποβλήθηκε για έλεγχο ασφαλείας.':'File saved and queued for a security scan.');
  }catch(e){error(e);}
  finally{uploadLock.current=false;setBusy(false);setUploadProgress(0);}
 };
 if(!data)return <div className="page-loading"><span className="loader"/></div>;
 const canWork=user.permissions?.includes('tuning.files.work')&&data.assigned_user_id===user.id;
 const canManage=user.permissions?.includes('tuning.orders.manage');
 const canReview=user.permissions?.includes('tuning.quality.review')&&data.assigned_user_id!==user.id;
 const canEscalate=canManage||canWork;
 const onHold=data.status==='on_hold';const canUploadOrder=['draft','submitted','working','partially_fulfilled','revision_requested'].includes(data.status);
 const hasActiveWork=data.items.some((item:any)=>!['fulfilled','cancelled'].includes(item.state));
 const canHold=canManage&&!onHold&&hasActiveWork&&['submitted','working','quality_review','revision_requested','partially_fulfilled'].includes(data.status);
 const canResolveEscalation=canManage&&data.escalation_status==='open';
 const outputFor=(itemId:string)=>data.assets.filter((file:any)=>file.role==='output'&&file.status==='clean'&&isReturnFileAsset(file)&&(file.item_id===itemId||(!file.item_id&&data.items.length===1)));
 return <><Link className="back-link" data-testid="tuning-order-back" to="/workspace/files"><ArrowLeft size={16}/>{t('files')}</Link>
  <PageHeading title={data.order_no} subtitle={`${data.customer_name} · ${data.vehicle||t('vehicle_fitment_pending')}`} action={<Badge value={data.status}/>}/>
  {(canHold||(canManage&&onHold)||(canEscalate&&!['draft','cancelled','fulfilled'].includes(data.status)&&data.escalation_status!=='open')||canResolveEscalation)&&<div className="tuning-order-actions" data-testid="tuning-workflow-actions">
   {canHold&&<Button variant="secondary small" data-testid="tuning-hold-order" onClick={()=>{setWorkflowAction('hold');setWorkflowReason('');setCustomerMessage('');}}>{language==='el'?'Παύση εργασίας':'Place on hold'}</Button>}
   {canManage&&onHold&&<Button variant="secondary small" data-testid="tuning-resume-order" onClick={()=>{setWorkflowAction('resume');setWorkflowReason('');setCustomerMessage('');}}>{language==='el'?'Συνέχιση εργασίας':'Resume work'}</Button>}
   {canEscalate&&!['draft','cancelled','fulfilled'].includes(data.status)&&data.escalation_status!=='open'&&<Button variant="secondary small" data-testid="tuning-escalate-order" onClick={()=>{setWorkflowAction('escalate');setWorkflowReason('');}}>{language==='el'?'Κλιμάκωση':'Escalate'}</Button>}
   {canResolveEscalation&&<Button variant="secondary small" data-testid="tuning-resolve-escalation" onClick={()=>{setWorkflowAction('resolve');setWorkflowReason('');}}>{language==='el'?'Επίλυση κλιμάκωσης':'Resolve escalation'}</Button>}
  </div>}
  {onHold&&data.hold_reason&&<Notice>{(language==='el'?'Εσωτερικός λόγος παύσης: ':'Internal hold reason: ')+data.hold_reason}</Notice>}
  {data.escalation_status==='open'&&data.escalation_reason&&<Notice>{(language==='el'?'Ανοιχτή κλιμάκωση: ':'Open escalation: ')+data.escalation_reason}</Notice>}
  <div className="tuning-order-meta"><span>{t('assigned_technician')}: <strong>{data.assigned_user_name||data.assigned_user_id||t('unassigned')}</strong></span><span>{t('updated_at')}: <DateText value={data.updated_at}/></span><span>{t('control_unit')}: <strong>{data.ecu||t('not_provided')}</strong></span></div>
  <div className="tuning-detail-grid"><section className="detail-section"><h2>{t('services')}</h2>{data.items.map((item:any)=><article className="tuning-service-row" key={item.id} data-testid={`tuning-detail-item-${item.id}`}><div className="tuning-service-title"><strong>{local(item.name)}</strong><Badge value={item.state}/></div><p>{item.token_price} {t('tokens')} · {language==='el'?`Αναθεωρήσεις ${item.revision_count||0}`:`Revisions ${item.revision_count||0}`}{item.sla_due_at&&<> · {language==='el'?'Εκτιμώμενος στόχος':'Estimated target'} <DateText value={item.sla_due_at}/></>}</p>{(item.quality_review?.technician_note||item.quality_review_history?.at(-1)?.reason)&&<Notice>{item.quality_review?.technician_note||item.quality_review_history?.at(-1)?.reason}</Notice>}<FileOrderRevisionChecklist item={item} language={language}/><FileOrderRevisionRequest orderId={id||''} item={item} language={language} canReview={!!user.permissions?.includes('tuning.orders.manage')} onChanged={load}/>
    {!onHold&&canWork&&['draft','working','revision_requested'].includes(item.state)&&<Button variant="secondary small" data-testid={`tuning-submit-review-${item.id}`} disabled={!outputFor(item.id).length} onClick={()=>{setAction({type:'submit',item});setAssetId('');setReason('');}}><ShieldCheck size={15}/>{t('submit_for_quality_review')}</Button>}
    {!onHold&&canReview&&item.state==='quality_review'&&<div className="tuning-review-actions"><Button variant="secondary small" data-testid={`tuning-approve-${item.id}`} onClick={()=>{setAction({type:'approve',item});setReason('');setRevisionChecklist('');}}>{t('approve_delivery')}</Button><Button variant="secondary small" data-testid={`tuning-request-revision-${item.id}`} onClick={()=>{setAction({type:'request_revision',item});setReason('');setRevisionChecklist('');}}>{t('request_revision')}</Button></div>}
    {item.state==='quality_review'&&<p className="tuning-review-note">{t('quality_review_pending')}</p>}
   </article>)}<FileOrderFitment items={data.items} language={language} controlUnits={data.technical_intake?.control_units||data.control_units||[]} vehicleSnapshot={data.technical_intake?.vehicle||null} customerReport={data.technical_intake?.customer_report||null}/><FileOrderConversation orderId={id||''} language={language} canMessage={!!user.permissions?.includes('file.write')} canRequest={!!user.permissions?.includes('file.write')} canInternal={!!user.permissions?.includes('tuning.orders.manage')}/><FileOrderTimeline history={data.status_history} t={t} showInternal/><FileOrderAnswers items={data.items} answers={data.answers||{}} local={local} title={t('file_order_answers')} yes={t('yes')} no={t('no')}/><p data-testid="tuning-order-notes">{data.notes}</p><Notice>{t('financial_gate')}</Notice></section>
   <section className="detail-section"><h2>{t('documents')}</h2>{canWork&&canUploadOrder&&<><Field label={t('upload_as')}><select data-testid="tuning-upload-role" value={role} onChange={e=>{const next=e.target.value;setRole(next);setAssetCategory(defaultFileAssetCategory(next));}}><option value="output">{t('technician_output')}</option><option value="input">{t('customer_input')}</option></select></Field>{role==='output'&&<Field label={language==='el'?'Αντικείμενο υπηρεσίας':'Service item'}><select required data-testid="tuning-upload-item" value={uploadItemId} onChange={e=>setUploadItemId(e.target.value)}><option value="">—</option>{data.items.filter((i:any)=>['draft','working','revision_requested'].includes(i.state)).map((i:any)=><option key={i.id} value={i.id}>{local(i.name)}</option>)}</select></Field>}<Field label={t("asset_category")}><select data-testid="tuning-upload-category" value={assetCategory} onChange={e=>setAssetCategory(e.target.value)}>{fileCategoriesForRole(role).map(category=><option key={category} value={category}>{t("file_category."+category)}</option>)}</select></Field><label className="upload-drop"><Upload size={22}/><span>{busy?`${language==='el'?'Μεταφόρτωση':'Uploading'} ${uploadProgress}%`:t('upload_file')}</span><small>20 MB · BIN / ORI / MOD / PDF / PNG / JPG / WebP / CSV / TXT / LOG</small><input data-testid="tuning-upload-file" type="file" disabled={busy||!canUploadOrder||(role==='output'&&!data.items.some((i:any)=>i.id===uploadItemId&&['draft','working','revision_requested'].includes(i.state)))} accept=".bin,.ori,.mod,.pdf,.png,.jpg,.jpeg,.webp,.txt,.csv,.log" onChange={upload}/></label>{busy&&<output role="status" aria-live="polite" data-testid="tuning-upload-progress">{uploadProgress}%</output>}</>}
    {data.assets.map((file:any)=><div className="file-asset-row" key={file.id} data-testid={`tuning-file-${file.id}`}><FileText size={18}/><div><strong>{file.original_filename}</strong><small>{t("file_category."+categoryForFileAsset(file))} · v{file.version_no}{file.item_id&&data.items.find((i:any)=>i.id===file.item_id)?` · ${local(data.items.find((i:any)=>i.id===file.item_id).name)}`:''}</small></div><Badge value={file.status}/>{file.status==='quarantined'&&<small>{language==='el'?'Σε αναμονή ελέγχου':'Awaiting scan'}</small>}{file.status==='rejected'&&<small>{language==='el'?'Απορρίφθηκε από έλεγχο':'Rejected by scan'}</small>}{file.status==='clean'&&<button aria-label={t('download_file')} data-testid={`tuning-download-${file.id}`} onClick={()=>download(`/files/${file.id}/download`,file.original_filename).catch(error)}><Download size={15}/></button>}</div>)}
    {!data.assets.length&&<p className="muted">{t('no_records')}</p>}
   </section></div>
  <Modal open={!!action} onClose={()=>setAction(null)} title={action?.type==='submit'?t('submit_for_quality_review'):action?.type==='approve'?t('approve_delivery'):t('request_revision')} description={action?.item?local(action.item.name):''}>
   <form onSubmit={e=>{e.preventDefault();perform();}}>{action?.type==='submit'&&<Field label={t('clean_output_file')}><select required data-testid="tuning-review-output" value={assetId} onChange={e=>setAssetId(e.target.value)}><option value="">—</option>{outputFor(action.item.id).map((file:any)=><option key={file.id} value={file.id}>{file.original_filename}</option>)}</select></Field>}<Field label={t('review_reason')}><textarea required minLength={5} maxLength={2000} data-testid="tuning-review-reason" value={reason} onChange={e=>setReason(e.target.value)}/></Field>{action?.type==='request_revision'&&<><Field label={language==='el'?'Λίστα ελέγχου αναθεώρησης':'Revision checklist'}><textarea required rows={4} maxLength={6000} data-testid="tuning-revision-checklist" value={revisionChecklist} onChange={e=>setRevisionChecklist(e.target.value)}/></Field><small>{language==='el'?'Γράψτε ένα συγκεκριμένο στοιχείο ανά γραμμή (έως 20).':'Write one specific check per line (up to 20).'}</small></>}<FormActions busy={busy||(action?.type==='submit'&&!assetId)||(action?.type==='request_revision'&&(!revisionChecklist.trim()||revisionChecklist.split(/\r?\n/).filter((item:string)=>item.trim()).length>20||revisionChecklist.split(/\r?\n/).some((item:string)=>item.trim().length>300)))} onClose={()=>setAction(null)}/></form>
  </Modal>
  <Modal open={!!workflowAction} onClose={()=>setWorkflowAction('')} title={workflowAction==='hold'?(language==='el'?'Παύση εργασίας':'Place order on hold'):workflowAction==='resume'?(language==='el'?'Συνέχιση εργασίας':'Resume order'):workflowAction==='escalate'?(language==='el'?'Κλιμάκωση εργασίας':'Escalate order'):(language==='el'?'Επίλυση κλιμάκωσης':'Resolve escalation')}>
   <form onSubmit={performWorkflow}><Field label={workflowAction==='resume'?(language==='el'?'Αιτιολογία συνέχισης':'Resume reason'):(language==='el'?'Αιτιολογία':'Reason')}><textarea required minLength={workflowAction==='resume'?3:5} maxLength={2000} data-testid="tuning-workflow-reason" value={workflowReason} onChange={e=>setWorkflowReason(e.target.value)}/></Field>{['hold','resume'].includes(workflowAction)&&<Field label={language==='el'?'Μήνυμα προς τον πελάτη (προαιρετικό)':'Customer message (optional)'}><textarea maxLength={500} data-testid="tuning-workflow-customer-message" value={customerMessage} onChange={e=>setCustomerMessage(e.target.value)}/></Field>}<FormActions busy={busy||workflowReason.trim().length<(workflowAction==='resume'?3:5)} onClose={()=>setWorkflowAction('')}/></form>
  </Modal>
 </>;
}
