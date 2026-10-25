import React,{useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {ShieldCheck,LockKeyhole,Check,ArrowUpRight,BrainCircuit,BookOpen,Settings2} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Tabs,Field,Modal,Notice,Empty,Badge,DateText} from '../components/Elements';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS,KNOWLEDGE_BASE} from '../ai-paths';
import EmailOutbox from '../components/EmailOutbox';
import AiOutboxReview from '../components/AiOutboxReview';
import FileScanReview from '../components/FileScanReview';
import FileRetentionReview from '../components/FileRetentionReview';
import LoyaltyProgramSettings from '../components/LoyaltyProgramSettings';
import RoleCapabilityMatrix from '../components/RoleCapabilityMatrix';
import UserPermissionOverrides from '../components/UserPermissionOverrides';
import DealerAccessAdmin from '../components/DealerAccessAdmin';
import PosWorkspace from './PosWorkspace';
import '../role-access.css';

const MODULE_ROLE_OPTIONS=[
 {role:'admin',label:'role_admin'},
 {role:'super_admin',label:'role_super_admin'},
 {role:'finance',label:'role_finance'},
 {role:'technician',label:'technician'},
 {role:'marketing',label:'marketing'},
 {role:'tuning_manager',label:'tuning_manager'},
 {role:'customer_support',label:'customer_support'},
 {role:'catalogue_manager',label:'catalogue_manager'},
 {role:'finance_manager',label:'finance_manager'},
 {role:'auditor',label:'auditor_read_only'},
 {role:'accountant_read_only',label:'accountant_read_only'},
];
const SUPER_ADMIN_CONTROLLED_ROLES=new Set(['admin','super_admin','finance','finance_manager','accountant_read_only']);
const LEGACY_INTEGRATION_TABS={email_outbox:'email_outbox',ai_outbox:'ai_outbox',file_scans:'file_scans',file_retention:'file_retention'};

export default function Administration(){
 const{t,error,user,language}=useApp();
 const[params,setParams]=useSearchParams();
 const requestedTab=params.get('tab')||'security';
 const tab=(LEGACY_INTEGRATION_TABS as any)[requestedTab]?'integrations':requestedTab;
 const integrationTab=params.get('integration')||(LEGACY_INTEGRATION_TABS as any)[requestedTab]||'overview';
 const canManagePrivilegedRoles=user.roles.includes('super_admin');
 const canManageDealerAccess=user.permissions.includes('dealer.relationships.manage');
 const canUsePos=['pos.read','pos.manage','pos.sell'].some(permission=>user.permissions.includes(permission));
 const[cap,setCap]=useState<any>(null),[ai,setAi]=useState<any>(null),[rows,setRows]=useState<any[]>([]),[confirm,setConfirm]=useState<any>(null),[permissionTarget,setPermissionTarget]=useState<any>(null);
 const tabs=['security','users','audit','integrations',...(user.permissions.includes('operations.alerts.read')?['operations_alerts']:[]),...(canManageDealerAccess?['dealer_access']:[]),...(canManagePrivilegedRoles?['role_capabilities']:[]),...(user.permissions.includes('tuning.promotions.manage')?['loyalty']:[])];
 const integrationTabs=['overview',...(user.permissions.includes('settings.write')?['email_outbox','ai_outbox','file_scans','file_retention']:[]),...(canUsePos?['pos']:[])];
 const selectedIntegrationTab=integrationTabs.includes(integrationTab)?integrationTab:'overview';
 const tabLabel=(key:string)=>{
  if(key==='users')return language==='el'?'Άτομα και πρόσβαση':'People & access';
  if(key==='audit')return language==='el'?'Ιστορικό ελέγχου':'Audit trail';
  if(key==='integrations')return language==='el'?'Ενσωματώσεις':'Integrations';
   if(key==='operations_alerts')return language==='el'?'Ειδοποιήσεις λειτουργίας':'Operations alerts';
  if(key==='dealer_access')return language==='el'?'Πρόσβαση συνεργατών':'Dealer access';
  if(key==='role_capabilities')return language==='el'?'Δικαιώματα ρόλων':'Role capabilities';
  if(key==='loyalty')return language==='el'?'Πόντοι επιβράβευσης':'Loyalty points';
  return t(key);
 };
 const integrationLabel=(key:string)=>{
  const en:any={overview:'Overview',email_outbox:'Email delivery',ai_outbox:'AI outbox',file_scans:'File scans',file_retention:'File retention',pos:'Point of Sale'};
  const el:any={overview:'Επισκόπηση',email_outbox:'Παράδοση email',ai_outbox:'Ουρά AI',file_scans:'Έλεγχοι αρχείων',file_retention:'Διατήρηση αρχείων',pos:'Σημείο πώλησης'};
  return (language==='el'?el:en)[key];
 };
 useResourceEffect(()=>{api('/capabilities').then(setCap).catch(error);api('/ai/status').then(setAi).catch(error);},[]);
 const load=()=>{if(tab==='audit')api('/admin/audit').then(setRows).catch(error);if(tab==='users')api('/admin/users').then(setRows).catch(error);};
 useResourceEffect(()=>{setRows([]);load();},[tab]);
 const changeSalesRole=async(row:any,role:string)=>{try{const roles=row.roles.filter((r:string)=>!['sales_manager','sales_rep'].includes(r));if(role)roles.push(role);await api('/admin/users/'+row.id+'/roles','PATCH',{roles});toast.success(t('saved'));load();}catch(e){error(e);}};
 const changeTuningRole=async(row:any,role:string,granted:boolean)=>{try{const roles=granted?[...new Set([...row.roles,role])]:row.roles.filter((r:string)=>r!==role);await api('/admin/users/'+row.id+'/roles','PATCH',{roles});toast.success(t('saved'));load();}catch(e){error(e);}};
 return <>
  <PageHeading title={language==='el'?'Διαχείριση':'Administration'} subtitle={t('settings_subtitle')}/>
  <Tabs items={tabs.map(key=>({id:key,label:tabLabel(key)}))} value={tab} onChange={value=>setParams(value==='integrations'?{tab:value,integration:'overview'}:{tab:value})}/>
  {tab==='security'?<><div className="security-banner"><ShieldCheck size={36}/><div><h2 data-testid="mfa-security-title">{t('mfa_enabled')}</h2><p data-testid="security-owner">{user.email}</p></div><Check size={22}/></div>{canManagePrivilegedRoles&&<EmergencySessionRevocation/>}<Sessions/><section className="detail-section"><h2>{t('launch_gates')}</h2><Notice>{t('financial_gate')}</Notice><Notice>{t('remote_unavailable')}</Notice><Notice>{t('email_gate')}</Notice></section></>:
   tab==='operations_alerts'?(user.permissions.includes('operations.alerts.read')?<OperationalAlerts/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='integrations'?<><Tabs items={integrationTabs.map(key=>({id:key,label:integrationLabel(key)}))} value={selectedIntegrationTab} onChange={value=>setParams({tab:'integrations',integration:value})}/>
   {selectedIntegrationTab==='overview'?<div className="integration-grid">
    <article className="rteq-ai-integration" data-testid="integration-rteq-ai-assistant"><div className="integration-icon"><BrainCircuit size={25}/></div><h3>RTEQ AI Assistant</h3><Badge value={ai?.enabled?'active':'inactive'}/><p>{t('knowledge_review_note')}</p><div><Link className="btn secondary small" data-testid="integration-open-rteq-ai" to={AI_ADMIN_ROOT}>{t('ai_open_assistant')}<ArrowUpRight size={15}/></Link>{user.permissions.includes('ai.manage')&&<Link className="text-link" data-testid="integration-ai-provider-settings" to={AI_PROVIDER_SETTINGS}><Settings2 size={14}/>{t('ai_provider_settings')}</Link>}<Link className="text-link" data-testid="integration-ai-knowledge-base" to={KNOWLEDGE_BASE}><BookOpen size={14}/>{t('knowledge_open_library')}</Link></div></article>
    {[{name:'MongoDB transactions',on:cap?.transactions},{name:'Private object storage',on:cap?.private_storage},{name:'Malware scanner',on:cap?.scanner},{name:'TeamViewer',on:cap?.remote},{name:'Card payments',on:cap?.card_payments},{name:'Email',on:cap?.email}].map(x=><article key={x.name} data-testid={'integration-'+x.name.toLowerCase().replaceAll(' ','-')}><div className="integration-icon"><LockKeyhole size={22}/></div><h3>{x.name}</h3><Badge value={x.on?'active':'pending'}/></article>)}
   </div>:selectedIntegrationTab==='email_outbox'?(user.permissions.includes('settings.write')?<EmailOutbox/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):selectedIntegrationTab==='ai_outbox'?(user.permissions.includes('settings.write')?<AiOutboxReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):selectedIntegrationTab==='file_scans'?(user.permissions.includes('settings.write')?<FileScanReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):selectedIntegrationTab==='file_retention'?(user.permissions.includes('settings.write')?<FileRetentionReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):selectedIntegrationTab==='pos'?(canUsePos?<PosWorkspace embedded/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):null}
  </>:tab==='dealer_access'?(canManageDealerAccess?<DealerAccessAdmin/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='role_capabilities'?(canManagePrivilegedRoles?<RoleCapabilityMatrix/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='loyalty'?(user.permissions.includes('tuning.promotions.manage')?<LoyaltyProgramSettings/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):rows.length?<div className="table-wrap"><table><thead><tr>{(tab==='users'?['name','email','role','sales_access','module_access','status','actions']:['date','name','activity','reference']).map(key=><th key={key}>{t(key)}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.id} data-testid={tab+'-row-'+row.id}>{tab==='users'?<><td>{row.name}</td><td>{row.email}</td><td>{row.roles.join(', ')}</td><td><select aria-label={'Sales role for '+row.name} data-testid={'sales-role-'+row.id} value={row.roles.find((x:string)=>['sales_manager','sales_rep'].includes(x))||''} disabled={row.id===user.id||row.bootstrap_owner} onChange={e=>changeSalesRole(row,e.target.value)}><option value="">{t('none')}</option><option value="sales_manager">{t('sales_manager')}</option><option value="sales_rep">{t('sales_rep')}</option></select></td><td><div className="role-checks" aria-label={'Module roles for '+row.name}>{MODULE_ROLE_OPTIONS.map(({role,label})=><label key={role}><input type="checkbox" data-testid={'module-role-'+role+'-'+row.id} checked={row.roles.includes(role)} disabled={row.id===user.id||row.bootstrap_owner||(SUPER_ADMIN_CONTROLLED_ROLES.has(role)&&!canManagePrivilegedRoles)} onChange={e=>changeTuningRole(row,role,e.target.checked)}/>{t(label)}</label>)}</div></td><td><Badge value={row.status}/></td><td>{canManagePrivilegedRoles&&row.id!==user.id&&!row.bootstrap_owner&&<button className="text-link" data-testid={'user-permissions-'+row.id} onClick={()=>setPermissionTarget(row)}>{language==='el'?'Δικαιώματα':'Permissions'}</button>}{row.id!==user.id&&<button className="text-link" data-testid={'user-toggle-'+row.id} onClick={()=>setConfirm(row)}>{t(row.status==='active'?'revoke':'enabled')}</button>}</td></>:<><td><DateText value={row.created_at}/></td><td>{row.actor_name}</td><td>{row.action}</td><td className="mono">{row.entity_id?.slice(0,8)||'—'}</td></>}</tr>)}</tbody></table></div>:<Empty/>}
  <Modal open={!!confirm} onClose={()=>setConfirm(null)} title={t('confirm_action')} description={t('confirm_text')}><p data-testid="user-change-target">{confirm?.email}</p><div className="form-actions"><Button variant="secondary" data-testid="user-change-cancel" onClick={()=>setConfirm(null)}>{t('cancel')}</Button><Button data-testid="user-change-confirm" onClick={async()=>{try{await api('/admin/users/'+confirm.id,'PATCH',{status:confirm.status==='active'?'disabled':'active'});setConfirm(null);load();toast.success(t('saved'));}catch(e){error(e);}}}>{t('continue')}</Button></div></Modal>
 {permissionTarget&&<UserPermissionOverrides target={permissionTarget} onClose={()=>setPermissionTarget(null)} onSaved={load}/>}
 </>;
}

function EmergencySessionRevocation(){
 const{error,language,refreshUser}=useApp();
 const[open,setOpen]=useState(false),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const submit=async(event:React.FormEvent)=>{
  event.preventDefault();setBusy(true);
  try{
   const result=await api('/admin/security/emergency-revoke-sessions','POST',{reason});
   toast.success(language==='el'?`Ανακλήθηκαν ${result.revoked_sessions} ενεργές συνεδρίες. Συνδεθείτε ξανά.`:`Revoked ${result.revoked_sessions} active sessions. Sign in again.`);
   setOpen(false);setReason('');await refreshUser();
  }catch(exception){error(exception);}finally{setBusy(false);}
 };
 return <>
  <section className="detail-section" data-testid="emergency-session-revocation">
   <h2>{language==='el'?'Απόκριση περιστατικού':'Incident response'}</h2>
   <p>{language==='el'?'Ανακαλεί αμέσως όλες τις ενεργές συνεδρίες προσωπικού, συνεργατών και πελατών, συμπεριλαμβανομένης της δικής σας.':'Immediately revokes all active staff, dealer, and customer sessions, including your own.'}</p>
   <div className="form-actions"><Button type="button" variant="secondary small" data-testid="emergency-revoke-open" onClick={()=>setOpen(true)}>{language==='el'?'Ανάκληση όλων των ενεργών συνεδριών':'Revoke all active sessions'}</Button></div>
  </section>
  <Modal open={open} onClose={()=>!busy&&setOpen(false)} title={language==='el'?'Επιβεβαίωση ανάκλησης συνεδριών':'Confirm emergency session revocation'} description={language==='el'?'Όλοι οι χρήστες θα χρειαστεί να συνδεθούν ξανά.':'Every user will need to sign in again.'}>
   <form onSubmit={submit}>
    <p>{language==='el'?'Η ενέργεια θα ανακληθεί και η δική σας συνεδρία. Καταγράψτε τον λόγο ή τον αριθμό περιστατικού.':'This also revokes your current session. Enter the reason or incident reference for the audit record.'}</p>
    <Field label={language==='el'?'Λόγος / αναφορά περιστατικού':'Reason / incident reference'}><textarea data-testid="emergency-revoke-reason" required minLength={5} maxLength={500} rows={3} value={reason} onChange={event=>setReason(event.target.value)}/></Field>
    <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} data-testid="emergency-revoke-cancel" onClick={()=>setOpen(false)}>{language==='el'?'Ακύρωση':'Cancel'}</Button><Button type="submit" variant="small" disabled={busy||reason.trim().length<5} data-testid="emergency-revoke-confirm">{busy?(language==='el'?'Σε εξέλιξη…':'Revoking…'):(language==='el'?'Ανάκληση συνεδριών':'Revoke sessions')}</Button></div>
   </form>
  </Modal>
 </>;
}

function Sessions(){const{t,error}=useApp();const[rows,setRows]=useState<any[]>([]);const load=()=>api('/auth/sessions').then(setRows).catch(error);useResourceEffect(()=>{load();},[]);return <section className="detail-section"><h2>{t('active_sessions')}</h2>{rows.map(session=><div className="session-row" key={session.id} data-testid={'session-'+session.id}><ShieldCheck size={21}/><div><strong>{session.current?t('current_session'):t('active_sessions')}</strong><small><DateText value={session.created_at}/></small></div>{!session.current&&<Button variant="secondary small" data-testid={'revoke-session-'+session.id} onClick={async()=>{try{await api('/auth/sessions/'+session.id,'DELETE');load();}catch(e){error(e);}}}>{t('revoke')}</Button>}</div>)}</section>;}

function OperationalAlerts(){
 const{error,language}=useApp();
 const[rows,setRows]=useState<any[]>([]),[target,setTarget]=useState<any>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const load=(reportError=false)=>api('/admin/operational-alerts').then(setRows).catch(exception=>{if(reportError)error(exception);});
 useResourceEffect(()=>{let active=true;load(true);const timer=window.setInterval(()=>{if(active)load();},30000);return()=>{active=false;window.clearInterval(timer);};},[]);
 const acknowledge=async(event:React.FormEvent)=>{event.preventDefault();if(!target)return;setBusy(true);try{await api(`/admin/operational-alerts/${target.id}/acknowledge`,'POST',{reason});setTarget(null);setReason('');await load();}catch(exception){error(exception);}finally{setBusy(false);}};
 const text=(en:string,el:string)=>language==='el'?el:en;
 return <>
  <section className="detail-section" data-testid="operations-alerts">
   <header><div><h2>{text('Operational alerts','Ειδοποιήσεις λειτουργίας')}</h2><p>{text('API errors, authentication anomalies, payment webhooks and work queues are checked every 30 seconds.','Τα σφάλματα API, οι ασυνήθιστες αποτυχίες σύνδεσης, οι ειδοποιήσεις πληρωμών και οι ουρές εργασιών ελέγχονται κάθε 30 δευτερόλεπτα.')}</p></div><Button variant="secondary small" data-testid="refresh-operations-alerts" onClick={()=>load(true)}>{text('Refresh','Ανανέωση')}</Button></header>
   {rows.length?<div className="operations-alert-list">{rows.map(alert=><article className="detail-section" key={alert.id} data-testid={`operations-alert-${alert.alert_key}`}>
    <div className="provider-summary"><strong>{alert.title}</strong><Badge value={alert.status}/><small><DateText value={alert.last_observed_at||alert.updated_at}/></small></div>
    <p>{alert.summary}</p><p>{text('Incident','Περιστατικό')} #{alert.incident_number} · {text('Observed','Μετρήθηκαν')}: {alert.observed_value}{alert.threshold?` / ${alert.threshold}`:''}</p>
    {alert.status==='acknowledged'&&alert.acknowledged_by&&<p>{text('Acknowledged by','Αναγνώριση από')}: {alert.acknowledged_by}</p>}
    <div className="form-actions"><Link className="text-link" data-testid={`operations-alert-action-${alert.id}`} to={alert.action_path}>{text('Open the relevant workflow','Άνοιγμα σχετικής εργασίας')}<ArrowUpRight size={15}/></Link>{alert.status==='open'&&<Button variant="secondary small" data-testid={`acknowledge-alert-${alert.id}`} onClick={()=>setTarget(alert)}>{text('Acknowledge','Αναγνώριση')}</Button>}</div>
   </article>)}</div>:<Empty/>}
  </section>
  <Modal open={!!target} onClose={()=>!busy&&setTarget(null)} title={text('Acknowledge operational alert','Αναγνώριση ειδοποίησης')} description={target?.title||''}>
   <form onSubmit={acknowledge}><Field label={text('Action taken or incident reference','Ενέργεια ή αναφορά περιστατικού')}><textarea required minLength={5} maxLength={500} rows={3} value={reason} onChange={event=>setReason(event.target.value)} data-testid="operations-alert-acknowledgement-reason"/></Field>
    <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setTarget(null)}>{text('Cancel','Ακύρωση')}</Button><Button type="submit" disabled={busy||reason.trim().length<5} data-testid="operations-alert-acknowledgement-submit">{text('Save acknowledgement','Αποθήκευση')}</Button></div>
   </form>
  </Modal>
 </>;
}
