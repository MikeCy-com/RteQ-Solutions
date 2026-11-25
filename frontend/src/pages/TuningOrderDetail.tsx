import React,{useEffect,useState} from 'react';
import {Link,useParams} from 'react-router-dom';
import {ArrowLeft,Download,FileText,Upload,ShieldCheck} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api,download} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Modal,Field,FormActions,Badge,DateText,Notice} from '../components/Elements';
import FileOrderAnswers from '../components/FileOrderAnswers';
import FileOrderTimeline from '../components/FileOrderTimeline';
import FileProcessingVisual from '../components/FileProcessingVisual';
import '../file-services-catalog.css';
import FileOrderFitment from '../components/FileOrderFitment';
import WinolsIntegrationPanel from '../components/WinolsIntegrationPanel';
import WinolsActionAlerts from '../components/WinolsActionAlerts';
import '../winols-action-alerts.css';
import FileOrderConversation from '../components/FileOrderConversation';
import FileOrderRevisionChecklist from '../components/FileOrderRevisionChecklist';
import FileOrderRevisionRequest from '../components/FileOrderRevisionRequest';
import FileTransferCard from '../components/FileTransferCard';
import {categoryForFileAsset,defaultFileAssetCategory,fileCategoriesForRole,isReturnFileAsset} from '../file-asset-categories';
import '../tuning-order.css';

export default function TuningOrderDetail(){
 const{id}=useParams();const{t,error,local,user,language}=useApp();
 const[data,setData]=useState<any>(null),[busy,setBusy]=useState(false),[role,setRole]=useState('output'),[assetCategory,setAssetCategory]=useState('return_file'),[uploadItemId,setUploadItemId]=useState(''),[action,setAction]=useState<any>(null),[workflowAction,setWorkflowAction]=useState(''),[workflowReason,setWorkflowReason]=useState(''),[customerMessage,setCustomerMessage]=useState(''),[assetId,setAssetId]=useState(''),[reason,setReason]=useState(''),[revisionChecklist,setRevisionChecklist]=useState('');
 const load=()=>{setData(null);return api(`/file-orders/${id}`).then(setData).catch(error);};
 useResourceEffect(()=>{setRole('output');setAssetCategory('return_file');setUploadItemId('');load();},[id]);
 const scanPending=Boolean(data?.assets?.some((asset:any)=>asset.status==='quarantined'));
 useEffect(()=>{
  if(!scanPending||!id)return;
  let active=true;
  const timer=window.setInterval(()=>{
   if(document.visibilityState!=='visible')return;
   api(`/file-orders/${id}`).then((row:any)=>{if(active)setData(row);}).catch(error);
  },12000);
  return()=>{active=false;window.clearInterval(timer);};
 },[id,scanPending,error]);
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
 if(!data)return <div className="page-loading"><span className="loader"/></div>;
 const canManage=user.permissions?.includes('tuning.orders.manage');
 const adminOverride=(user.roles||[]).some((role:string)=>['admin','super_admin'].includes(role))
  &&canManage&&user.permissions?.includes('file.write');
 const canWork=user.permissions?.includes('tuning.files.work')&&(data.assigned_user_id===user.id||adminOverride);
 const canReview=user.permissions?.includes('tuning.quality.review')&&data.assigned_user_id!==user.id;
 const canReviewItem=(item:any)=>canReview&&item.quality_review?.submitted_by!==user.id
  &&!data.assets.some((asset:any)=>asset.id===item.review_asset_id&&asset.created_by===user.id);
 const canEscalate=canManage||canWork;
 const onHold=data.status==='on_hold';const canUploadOrder=['draft','submitted','working','partially_fulfilled','revision_requested'].includes(data.status);
 const hasActiveWork=data.items.some((item:any)=>!['fulfilled','cancelled'].includes(item.state));
 const canHold=canManage&&!onHold&&hasActiveWork&&['submitted','working','quality_review','revision_requested','partially_fulfilled'].includes(data.status);
 const canResolveEscalation=canManage&&data.escalation_status==='open';
 const outputFor=(itemId:string)=>data.assets.filter((file:any)=>file.role==='output'&&file.status==='clean'&&isReturnFileAsset(file)&&(file.item_id===itemId||(!file.item_id&&data.items.length===1)));
 return <><Link className="back-link" data-testid="tuning-order-back" to="/workspace/files"><ArrowLeft size={16}/>{t('files')}</Link>
  <PageHeading title={data.order_no} subtitle={`${data.customer_name} · ${data.vehicle||t('vehicle_fitment_pending')}`} action={data.status==='fulfilled'?<span className="file-order-closed-badge" data-testid="staff-file-order-closed">{language==='el'?'Κλειστή · Παραδόθηκε':'Closed · Delivered'}</span>:<Badge value={data.status}/>}/>
  <FileProcessingVisual language={language} orderNo={data.order_no} stage={data.status==='fulfilled'?'ready':data.status==='quality_review'||data.status==='partially_fulfilled'?'quality_check':data.status==='revision_requested'?'revision_processing':data.status==='on_hold'?'additional_review':data.status==='working'?'processing':data.status==='submitted'?(data.assigned_user_id?'received_by_technician':'received'):data.status==='cancelled'?'cancelled':'awaiting_upload'}/>
  {(canHold||(canManage&&onHold)||(canEscalate&&!['draft','cancelled','fulfilled'].includes(data.status)&&data.escalation_status!=='open')||canResolveEscalation)&&<div className="tuning-order-actions" data-testid="tuning-workflow-actions">
   {canHold&&<Button variant="secondary small" data-testid="tuning-hold-order" onClick={()=>{setWorkflowAction('hold');setWorkflowReason('');setCustomerMessage('');}}>{language==='el'?'Παύση εργασίας':'Place on hold'}</Button>}
   {canManage&&onHold&&<Button variant="secondary small" data-testid="tuning-resume-order" onClick={()=>{setWorkflowAction('resume');setWorkflowReason('');setCustomerMessage('');}}>{language==='el'?'Συνέχιση εργασίας':'Resume work'}</Button>}
   {canEscalate&&!['draft','cancelled','fulfilled'].includes(data.status)&&data.escalation_status!=='open'&&<Button variant="secondary small" data-testid="tuning-escalate-order" onClick={()=>{setWorkflowAction('escalate');setWorkflowReason('');}}>{language==='el'?'Κλιμάκωση':'Escalate'}</Button>}
   {canResolveEscalation&&<Button variant="secondary small" data-testid="tuning-resolve-escalation" onClick={()=>{setWorkflowAction('resolve');setWorkflowReason('');}}>{language==='el'?'Επίλυση κλιμάκωσης':'Resolve escalation'}</Button>}
  </div>}
  {onHold&&data.hold_reason&&<Notice>{(language==='el'?'Εσωτερικός λόγος παύσης: ':'Internal hold reason: ')+data.hold_reason}</Notice>}
  {data.escalation_status==='open'&&data.escalation_reason&&<Notice>{(language==='el'?'Ανοιχτή κλιμάκωση: ':'Open escalation: ')+data.escalation_reason}</Notice>}
  {user.permissions?.includes('tuning.orders.read')&&<WinolsActionAlerts language={language} onError={error} orderId={id||''}/>}<div className="tuning-order-meta"><span>{t('assigned_technician')}: <strong>{data.assigned_user_name||data.assigned_user_id||t('unassigned')}</strong></span><span>{t('updated_at')}: <DateText value={data.updated_at}/></span><span>{t('control_unit')}: <strong>{data.ecu||t('not_provided')}</strong></span></div>
  <div className="tuning-detail-grid"><section className="detail-section"><h2>{t('services')}</h2>{data.items.map((item:any)=><article className="tuning-service-row" key={item.id} data-testid={`tuning-detail-item-${item.id}`}><div className="tuning-service-title"><strong>{local(item.name)}</strong><Badge value={item.state}/></div><p>{item.token_price} {t('tokens')} · {language==='el'?`Αναθεωρήσεις ${item.revision_count||0}`:`Revisions ${item.revision_count||0}`}{item.sla_due_at&&<> · {language==='el'?'Εκτιμώμενος στόχος':'Estimated target'} <DateText value={item.sla_due_at}/></>}</p>{(item.quality_review?.technician_note||item.quality_review_history?.at(-1)?.reason)&&<Notice>{item.quality_review?.technician_note||item.quality_review_history?.at(-1)?.reason}</Notice>}<FileOrderRevisionChecklist item={item} language={language}/><FileOrderRevisionRequest orderId={id||''} item={item} language={language} canReview={!!user.permissions?.includes('tuning.orders.manage')} onChanged={load}/>
    {!onHold&&canWork&&['draft','working','revision_requested'].includes(item.state)&&<Button variant="secondary small" data-testid={`tuning-submit-review-${item.id}`} disabled={!outputFor(item.id).length} onClick={()=>{setAction({type:'submit',item});setAssetId('');setReason('');}}><ShieldCheck size={15}/>{t('submit_for_quality_review')}</Button>}
    {!onHold&&canReviewItem(item)&&item.state==='quality_review'&&<div className="tuning-review-actions"><Button variant="secondary small" data-testid={`tuning-approve-${item.id}`} onClick={()=>{setAction({type:'approve',item});setReason('');setRevisionChecklist('');}}>{t('approve_delivery')}</Button><Button variant="secondary small" data-testid={`tuning-request-revision-${item.id}`} onClick={()=>{setAction({type:'request_revision',item});setReason('');setRevisionChecklist('');}}>{t('request_revision')}</Button></div>}
    {item.state==='quality_review'&&<p className="tuning-review-note">{t('quality_review_pending')}</p>}
   </article>)}<FileOrderFitment items={data.items} language={language} controlUnits={data.technical_intake?.control_units||data.control_units||[]} vehicleSnapshot={data.technical_intake?.vehicle||null} customerReport={data.technical_intake?.customer_report||null} readMethod={data.technical_intake?.read_method||null}/>{user.permissions?.includes('tuning.orders.read')&&<WinolsIntegrationPanel orderId={id||''} language={language} canManage={!!canManage} onError={error} items={data.items} assets={data.assets}/>}<FileOrderConversation orderId={id||''} language={language} canMessage={!!user.permissions?.includes('file.write')} canRequest={!!user.permissions?.includes('file.write')} canInternal={!!user.permissions?.includes('tuning.orders.manage')}/><FileOrderTimeline history={data.status_history} t={t} showInternal/><FileOrderAnswers items={data.items} answers={data.answers||{}} local={local} title={t('file_order_answers')} yes={t('yes')} no={t('no')}/><p data-testid="tuning-order-notes">{data.notes}</p><Notice>{t('financial_gate')}</Notice></section>
   <section className="detail-section"><h2>{t('documents')}</h2>{scanPending&&<Notice>{language==='el'?'Γίνεται έλεγχος ασφαλείας των νέων αρχείων. Η υποβολή για ποιοτικό έλεγχο ξεκλειδώνει όταν το αρχείο έχει κατάσταση «καθαρό».':'New versions are being scanned. Submit for quality review becomes available only after the file is marked clean.'}</Notice>}<Button variant="secondary small" data-testid="tuning-refresh-files" onClick={()=>load()}>{language==='el'?'Ανανέωση αρχείων':'Refresh file status'}</Button><p className="tuning-file-instructions" data-testid="tuning-file-workflow-guide">{language==='el'?'Κατεβάστε το αρχικό αρχείο, ανεβάστε την επεξεργασμένη έκδοση στην ίδια παραγγελία και στο σωστό αντικείμενο υπηρεσίας. Έπειτα υποβάλετέ την για ανεξάρτητο έλεγχο πριν από την παράδοση.':'Download the original read, upload your modified version to this same order and service item, then send it for independent quality review before customer delivery.'}</p>{canWork&&canUploadOrder&&<><Field label={t('upload_as')}><select data-testid="tuning-upload-role" value={role} onChange={e=>{const next=e.target.value;setRole(next);setAssetCategory(defaultFileAssetCategory(next));}}><option value="output">{t('technician_output')}</option><option value="input">{t('customer_input')}</option></select></Field>{role==='output'&&<Field label={language==='el'?'Αντικείμενο υπηρεσίας':'Service item'}><select required data-testid="tuning-upload-item" value={uploadItemId} onChange={e=>setUploadItemId(e.target.value)}><option value="">—</option>{data.items.filter((i:any)=>['draft','working','revision_requested'].includes(i.state)).map((i:any)=><option key={i.id} value={i.id}>{local(i.name)}</option>)}</select></Field>}<Field label={t("asset_category")}><select data-testid="tuning-upload-category" value={assetCategory} onChange={e=>setAssetCategory(e.target.value)}>{fileCategoriesForRole(role).map(category=><option key={category} value={category}>{t("file_category."+category)}</option>)}</select></Field><FileTransferCard orderId={id||''} role={role as 'input'|'output'} category={assetCategory} itemId={role==='output'?uploadItemId:undefined} language={language} testId="tuning-upload" inputTestId="tuning-upload-file" disabled={busy||!canUploadOrder||(role==='output'&&!data.items.some((i:any)=>i.id===uploadItemId&&['draft','working','revision_requested'].includes(i.state)))} onUploaded={()=>{toast.success(t('saved'));return load();}} onError={error}/></>}
    {data.assets.map((file:any)=><div className="file-asset-row" key={file.id} data-testid={`tuning-file-${file.id}`}><FileText size={18}/><div><strong>{file.original_filename}</strong><small>{t("file_category."+categoryForFileAsset(file))} · v{file.version_no}{file.item_id&&data.items.find((i:any)=>i.id===file.item_id)?` · ${local(data.items.find((i:any)=>i.id===file.item_id).name)}`:''}</small></div><Badge value={file.status}/>{file.status==='clean'&&<button aria-label={t('download_file')} data-testid={`tuning-download-${file.id}`} onClick={()=>download(`/files/${file.id}/download`,file.original_filename).catch(error)}><Download size={15}/></button>}</div>)}
    {!data.assets.length&&<p className="muted">{t('no_records')}</p>}
   </section></div>
  <Modal open={!!action} onClose={()=>setAction(null)} title={action?.type==='submit'?t('submit_for_quality_review'):action?.type==='approve'?t('approve_delivery'):t('request_revision')} description={action?.item?local(action.item.name):''}>
   <form onSubmit={e=>{e.preventDefault();perform();}}>{action?.type==='submit'&&<Field label={t('clean_output_file')}><select required data-testid="tuning-review-output" value={assetId} onChange={e=>setAssetId(e.target.value)}><option value="">—</option>{outputFor(action.item.id).map((file:any)=><option key={file.id} value={file.id}>{file.original_filename} · v{file.version_no||1}</option>)}</select></Field>}<Field label={t('review_reason')}><textarea required minLength={5} maxLength={2000} data-testid="tuning-review-reason" value={reason} onChange={e=>setReason(e.target.value)}/></Field>{action?.type==='request_revision'&&<><Field label={language==='el'?'Λίστα ελέγχου αναθεώρησης':'Revision checklist'}><textarea required rows={4} maxLength={6000} data-testid="tuning-revision-checklist" value={revisionChecklist} onChange={e=>setRevisionChecklist(e.target.value)}/></Field><small>{language==='el'?'Γράψτε ένα συγκεκριμένο στοιχείο ανά γραμμή (έως 20).':'Write one specific check per line (up to 20).'}</small></>}<FormActions busy={busy||(action?.type==='submit'&&!assetId)||(action?.type==='request_revision'&&(!revisionChecklist.trim()||revisionChecklist.split(/\r?\n/).filter((item:string)=>item.trim()).length>20||revisionChecklist.split(/\r?\n/).some((item:string)=>item.trim().length>300)))} onClose={()=>setAction(null)}/></form>
  </Modal>
  <Modal open={!!workflowAction} onClose={()=>setWorkflowAction('')} title={workflowAction==='hold'?(language==='el'?'Παύση εργασίας':'Place order on hold'):workflowAction==='resume'?(language==='el'?'Συνέχιση εργασίας':'Resume order'):workflowAction==='escalate'?(language==='el'?'Κλιμάκωση εργασίας':'Escalate order'):(language==='el'?'Επίλυση κλιμάκωσης':'Resolve escalation')}>
   <form onSubmit={performWorkflow}><Field label={workflowAction==='resume'?(language==='el'?'Αιτιολογία συνέχισης':'Resume reason'):(language==='el'?'Αιτιολογία':'Reason')}><textarea required minLength={workflowAction==='resume'?3:5} maxLength={2000} data-testid="tuning-workflow-reason" value={workflowReason} onChange={e=>setWorkflowReason(e.target.value)}/></Field>{['hold','resume'].includes(workflowAction)&&<Field label={language==='el'?'Μήνυμα προς τον πελάτη (προαιρετικό)':'Customer message (optional)'}><textarea maxLength={500} data-testid="tuning-workflow-customer-message" value={customerMessage} onChange={e=>setCustomerMessage(e.target.value)}/></Field>}<FormActions busy={busy||workflowReason.trim().length<(workflowAction==='resume'?3:5)} onClose={()=>setWorkflowAction('')}/></form>
  </Modal>
 </>;
}
