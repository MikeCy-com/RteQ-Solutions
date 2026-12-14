import {useEditConfirmation} from '../components/EditConfirmation';
import React,{useRef,useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {ShieldCheck,Check,ArrowUpRight,Users,KeyRound,FileClock,Building2,CreditCard,Store,Monitor,Plug,Bell,ChevronRight,Award} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Tabs,Field,Modal,Notice,Empty,Badge,DateText} from '../components/Elements';
import EmailOutbox from '../components/EmailOutbox';
import DeliveryProviderSettings from '../components/DeliveryProviderSettings';
import AiOutboxReview from '../components/AiOutboxReview';
import FileScanReview from '../components/FileScanReview';
import OperationalHealth from '../components/OperationalHealth';
import FileRetentionReview from '../components/FileRetentionReview';
import LoyaltyProgramSettings from '../components/LoyaltyProgramSettings';
import RoleCapabilityMatrix from '../components/RoleCapabilityMatrix';
import UserPermissionOverrides from '../components/UserPermissionOverrides';
import DealerAccessAdmin from '../components/DealerAccessAdmin';
import {administrationNavigationGroups,administrationPageTabs,integrationSettingsTabs,resolveAdministrationTab,resolveIntegrationTab} from './administration-navigation';
import PosWorkspace from './PosWorkspace';
import {AIIntegrationSettings,IntegrationOverview} from '../components/IntegrationOverview';
import '../role-access.css';
import '../administration-workspace.css';
const ShopDisplay=React.lazy(()=>import('./ShopDisplay'));
const PaymentsAdmin=React.lazy(()=>import('./WorkflowPages').then(module=>({default:module.PaymentsAdmin})));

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
const SettingsIconFallback=ShieldCheck;
export default function Administration(){
 const{t,error,user,language}=useApp();
 const roleConfirmation=useEditConfirmation();
 const [savingRoles,setSavingRoles]=useState(false);
 const[params,setParams]=useSearchParams();
 const requestedTab=params.get('tab')||'security';
 const resolvedTab=resolveAdministrationTab(requestedTab,params.get('integration'));
 const tabs=administrationPageTabs(user);
 const tab=tabs.includes(resolvedTab)?resolvedTab:(tabs[0]||'security');
 const integrationTab=resolveIntegrationTab(requestedTab,params.get('integration'));
 const navigationGroups=administrationNavigationGroups(user);
 const canManagePrivilegedRoles=user.roles.includes('super_admin');
 const canManageDealerAccess=user.permissions.includes('dealer.relationships.manage');
 const[rows,setRows]=useState<any[]>([]),[customRoles,setCustomRoles]=useState<any[]>([]),[confirm,setConfirm]=useState<any>(null),[permissionTarget,setPermissionTarget]=useState<any>(null);
 const [peopleSearch,setPeopleSearch]=useState('');
 const visibleRows=tab==='users'?rows.filter(row=>[row.name,row.email,...(row.roles||[])].join(' ').toLowerCase().includes(peopleSearch.trim().toLowerCase())):rows;
 const integrationTabs=integrationSettingsTabs(user);
 const selectedIntegrationTab=integrationTabs.includes(integrationTab)?integrationTab:'overview';
 const integrationContent=()=>{
  const denied=<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>;
  switch(selectedIntegrationTab){
   case 'overview':return <IntegrationOverview/>;
   case 'ai':return user.permissions.includes('settings.write')&&user.permissions.includes('ai.manage')?<AIIntegrationSettings/>:denied;
   case 'email_outbox':return user.permissions.includes('settings.write')?<EmailOutbox/>:denied;
   case 'delivery_providers':return user.permissions.includes('settings.write')?<DeliveryProviderSettings/>:denied;
   case 'ai_outbox':return user.permissions.includes('settings.write')?<AiOutboxReview/>:denied;
   case 'file_scans':return user.permissions.includes('settings.write')?<FileScanReview/>:denied;
   case 'file_retention':return user.permissions.includes('settings.write')?<FileRetentionReview/>:denied;
   case 'role_capabilities':return canManagePrivilegedRoles?<RoleCapabilityMatrix/>:denied;
   default:return null;
  }
 };
 const tabLabel=(key:string)=>{
  if(key==='roles')return language==='el'?'Ρόλοι και δικαιώματα':'Roles & permissions';
  if(key==='users')return language==='el'?'Άτομα και πρόσβαση':'People & access';
  if(key==='audit')return language==='el'?'Ιστορικό ελέγχου':'Audit trail';
  if(key==='integrations')return language==='el'?'Ενσωματώσεις':'Integrations';
   if(key==='operations_alerts')return language==='el'?'Ειδοποιήσεις λειτουργίας':'Operations alerts';
  if(key==='dealer_access')return language==='el'?'Πρόσβαση συνεργατών':'Dealer access';
  if(key==='role_capabilities')return language==='el'?'Δικαιώματα ρόλων':'Role capabilities';
  if(key==='loyalty')return language==='el'?'Πόντοι επιβράβευσης':'Loyalty points';
  if(key==='payment_providers')return language==='el'?'Πάροχοι πληρωμών':'Payment providers';
  if(key==='customer_shop')return language==='el'?'Κατάστημα πελατών':'Customer shop';
  if(key==='pos')return language==='el'?'Σημείο πώλησης':'Point of Sale';
  return t(key);
 };
  const integrationLabel=(key:string)=>{
   const en:any={overview:'Overview',ai:'AI & Knowledge',email_outbox:'Email delivery',delivery_providers:'SMTP & Twilio',ai_outbox:'AI outbox',file_scans:'File scans',file_retention:'File retention',role_capabilities:'Role capabilities'};
   const el:any={overview:'Επισκόπηση',ai:'AI και βάση γνώσεων',email_outbox:'Παράδοση email',delivery_providers:'SMTP & Twilio',ai_outbox:'Ουρά AI',file_scans:'Έλεγχοι αρχείων',file_retention:'Διατήρηση αρχείων',role_capabilities:'Δικαιώματα ρόλων'};
  return (language==='el'?el:en)[key];
 };
 const load=()=>{if(tab==='audit')api('/admin/audit').then(setRows).catch(error);if(tab==='users')api('/admin/users').then(setRows).catch(error);};
 useResourceEffect(()=>{setRows([]);load();},[tab]);
 useResourceEffect(()=>{if(canManagePrivilegedRoles&&tab==='users')api('/admin/roles').then(setCustomRoles).catch(error);else setCustomRoles([]);},[tab,canManagePrivilegedRoles]);
 const saveRoles=async(row:any,roles:string[])=>{
  if(savingRoles)return;
  const added=roles.filter(role=>!row.roles.includes(role));
  const removed=row.roles.filter((role:string)=>!roles.includes(role));
  if(!added.length&&!removed.length)return;
  const roleName=(role:string)=>{
   const custom=customRoles.find(item=>item.key===role);
   if(custom)return language==='el'?custom.name_el:custom.name_en;
   return t(MODULE_ROLE_OPTIONS.find(item=>item.role===role)?.label||role);
  };
  const summary=[
   row.name,row.email,
   added.length?(language==='el'?'Προσθήκη ':'Add ')+added.map(roleName).join(', '):'',
   removed.length?(language==='el'?'Αφαίρεση ':'Remove ')+removed.map(roleName).join(', '):'',
   language==='el'?'Άμεση εφαρμογή':'Takes effect immediately',
  ].filter(Boolean).join(' · ');
  if(roleConfirmation.quick&&!await roleConfirmation.ask('save',summary))return;
  setSavingRoles(true);
  try{
   await api('/admin/users/'+row.id+'/roles','PATCH',{roles});
   setRows(current=>current.map(person=>person.id===row.id?{...person,roles}:person));
   toast.success(t('saved'));
  }catch(e){error(e);}finally{setSavingRoles(false);}
 };
 const changeSalesRole=(row:any,role:string)=>{
  const roles=row.roles.filter((r:string)=>!['sales_manager','sales_rep'].includes(r));
  if(role)roles.push(role);
  return saveRoles(row,roles);
 };
 const toggleRole=(row:any,role:string,granted:boolean)=>saveRoles(row,granted?[...new Set<string>([...row.roles,role])]:row.roles.filter((r:string)=>r!==role));
 return <>
  <PageHeading title={language==='el'?'Διαχείριση':'Administration'} subtitle={t('settings_subtitle')}/>
  <div className="administration-settings-layout" data-testid="administration-settings-layout">
   <nav className="administration-settings-nav" aria-label={language==='el'?'Κατηγορίες διαχείρισης':'Administration categories'} data-testid="administration-settings-nav">
    {navigationGroups.map(group=><section className="administration-settings-group" key={group.id}>
     <h2>{group.id==='access'?(language==='el'?'Πρόσβαση και ασφάλεια':'Access & security'):group.id==='business'?(language==='el'?'Ρυθμίσεις επιχείρησης':'Business setup'):group.id==='connections'?(language==='el'?'Συνδέσεις και υπηρεσίες':'Connections & services'):(language==='el'?'Λειτουργίες':'Operations')}</h2>
     <div>{group.items.map(item=>{
      const Icon=({security:ShieldCheck,users:Users,roles:KeyRound,dealer_access:Building2,audit:FileClock,payment_providers:CreditCard,customer_shop:Store,pos:Monitor,loyalty:Award,integrations:Plug,operations_alerts:Bell} as Record<string,any>)[item.id]||SettingsIconFallback;
      return <button type="button" key={item.id} className={'administration-settings-item'+(tab===item.id?' is-active':'')} aria-current={tab===item.id?'page':undefined} data-testid={'admin-settings-'+item.id} onClick={()=>setParams(item.id==='integrations'?{tab:'integrations',integration:'overview'}:{tab:item.id})}>
       <span className="administration-settings-icon"><Icon size={18}/></span>
       <span className="administration-settings-copy"><strong>{tabLabel(item.id)}</strong><small>{language==='el'?({security:'Συνεδρίες, MFA και απόκριση περιστατικών.',users:'Προσωπικό, ρόλοι και πρόσβαση λογαριασμών.',roles:'Δικαιώματα ρόλων και πρόσβαση διαχειριστών.',dealer_access:'Οργανισμοί συνεργατών και εξουσιοδοτήσεις.',audit:'Ιστορικό αλλαγών και ελέγχων.',payment_providers:'Stripe, Revolut και ετοιμότητα πληρωμών.',customer_shop:'Διαχείριση της προβολής του My Shop.',pos:'Ταμειακές, τερματικά, αποδείξεις και βάρδιες.',loyalty:'Πόντοι, ανταμοιβές και κανόνες επιβράβευσης.',integrations:'Email, AI, αποθήκευση και υπηρεσίες.',operations_alerts:'Υγεία συστήματος, συμβάντα και ειδοποιήσεις.'} as Record<string,string>)[item.id]:item.description}</small></span>
       <ChevronRight size={15} className="administration-settings-chevron"/>
      </button>;
     })}</div>
    </section>)}
   </nav>
   <div className="administration-settings-main">
    <header className="administration-settings-heading">
     <div><span className="eyebrow">{language==='el'?'ΔΙΑΧΕΙΡΙΣΗ':'ADMINISTRATION'}</span><h2>{tabLabel(tab)}</h2><p>{language==='el'?({security:'Προστασία λογαριασμών και ενεργών συνεδριών.',users:'Διαχειριστείτε άτομα, πρόσβαση και ρόλους.',roles:'Ελέγξτε τις δυνατότητες και τα δικαιώματα ρόλων.',audit:'Εξετάστε το ιστορικό ενεργειών του συστήματος.',dealer_access:'Διαχειριστείτε την πρόσβαση συνεργατών.',payment_providers:'Επιλέξτε και ρυθμίστε τους παρόχους πληρωμών.',customer_shop:'Επιλέξτε τι εμφανίζεται στο My Shop των πελατών.',pos:'Διαχειριστείτε το σημείο πώλησης.',loyalty:'Ρυθμίστε το πρόγραμμα πόντων και ανταμοιβών.',integrations:'Διαχειριστείτε τις συνδέσεις και τις υπηρεσίες του RTEQ OS.',operations_alerts:'Παρακολουθήστε την υγεία και τα λειτουργικά συμβάντα.'} as Record<string,string>)[tab]:'Manage access, business setup, integrations and system operations from one place.'}</p></div>
    </header>
    {tab==='users'&&<div className="access-tools">
     <label>{language==='el'?'Αναζήτηση ατόμων':'Find a person or role'}<input type="search" value={peopleSearch} onChange={e=>setPeopleSearch(e.target.value)}/></label>
     {canManagePrivilegedRoles&&<Button variant="secondary" onClick={()=>setParams({tab:'roles'})}>{language==='el'?'Διαχείριση ρόλων':'Manage roles & permissions'}</Button>}
     <small>{language==='el'?'Οι αλλαγές ρόλων εφαρμόζονται αμέσως.':'Role changes take effect immediately when saved. For customers, use Workshop access on the customer record.'}</small>
    </div>}
    {tab==='roles'?(canManagePrivilegedRoles?<><div className="access-tools"><Button variant="secondary" onClick={()=>setParams({tab:'users'})}>{language==='el'?'Ανάθεση σε προσωπικό':'Assign roles to people'}</Button></div><RoleCapabilityMatrix/></>:<Notice>Access denied</Notice>):tab==='security'?<><div className="security-banner"><ShieldCheck size={36}/><div><h2 data-testid="mfa-security-title">{t('mfa_enabled')}</h2><p data-testid="security-owner">{user.email}</p></div><Check size={22}/></div>{canManagePrivilegedRoles&&<EmergencySessionRevocation/>}<Sessions/><section className="detail-section"><h2>{t('launch_gates')}</h2><Notice>{t('financial_gate')}</Notice><Notice>{t('remote_unavailable')}</Notice><Notice>{t('email_gate')}</Notice></section></>:
     tab==='operations_alerts'?(user.permissions.includes('operations.alerts.read')?<OperationalAlerts/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='integrations'?<><div className="administration-integrations"><Tabs items={integrationTabs.map(key=>({id:key,label:integrationLabel(key)}))} value={selectedIntegrationTab} onChange={value=>setParams({tab:'integrations',integration:value})}/></div>{integrationContent()}</>:
     tab==='dealer_access'?(canManageDealerAccess?<DealerAccessAdmin/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):
     tab==='payment_providers'?(user.permissions.includes('settings.write')?<React.Suspense fallback={<div className="page-loading"><span className="loader"/></div>}><PaymentsAdmin embedded/></React.Suspense>:<Notice>Access denied</Notice>):
     tab==='customer_shop'?<React.Suspense fallback={<div className="page-loading"><span className="loader"/></div>}><ShopDisplay embedded/></React.Suspense>:
     tab==='pos'?(user.permissions.some(permission=>['pos.read','pos.manage','pos.sell'].includes(permission))?<PosWorkspace embedded/>:<Notice>Access denied</Notice>):tab==='loyalty'?(user.permissions.includes('tuning.promotions.manage')?<LoyaltyProgramSettings/>:<Notice>Access denied</Notice>):
     visibleRows.length?<div className="table-wrap"><table><thead><tr>{(tab==='users'?['name','email','role','sales_access','module_access','status','actions']:['date','name','activity','reference']).map(key=><th key={key}>{t(key)}</th>)}</tr></thead><tbody>{visibleRows.map(row=><tr key={row.id} data-testid={tab+'-row-'+row.id}>{tab==='users'?<><td>{row.name}</td><td>{row.email}</td><td>{row.roles.join(', ')}</td><td><select aria-label={'Sales role for '+row.name} data-testid={'sales-role-'+row.id} value={row.roles.find((x:string)=>['sales_manager','sales_rep'].includes(x))||''} disabled={savingRoles||row.id===user.id||row.bootstrap_owner||row.roles.some((r:string)=>['customer','dealer'].includes(r))} onChange={e=>changeSalesRole(row,e.target.value)}><option value="">{t('none')}</option><option value="sales_manager">{t('sales_manager')}</option><option value="sales_rep">{t('sales_rep')}</option></select></td><td><div className="role-checks" aria-label={'Module roles for '+row.name}>{MODULE_ROLE_OPTIONS.map(({role,label})=><label key={role}><input type="checkbox" data-testid={'module-role-'+role+'-'+row.id} checked={row.roles.includes(role)} disabled={savingRoles||row.id===user.id||row.bootstrap_owner||row.roles.some((r:string)=>['customer','dealer'].includes(r))||(SUPER_ADMIN_CONTROLLED_ROLES.has(role)&&!canManagePrivilegedRoles)} onChange={e=>toggleRole(row,role,e.target.checked)}/>{t(label)}</label>)}</div>{canManagePrivilegedRoles&&customRoles.length>0&&!row.roles.some((role:string)=>["customer","dealer"].includes(role))&&<div className="role-checks" aria-label={"Custom roles for "+row.name}>{customRoles.map((customRole:any)=><label key={customRole.key}><input type="checkbox" data-testid={"custom-role-"+customRole.key+"-"+row.id} checked={row.roles.includes(customRole.key)} disabled={savingRoles||row.id===user.id||row.bootstrap_owner||row.roles.some((r:string)=>['customer','dealer'].includes(r))} onChange={event=>toggleRole(row,customRole.key,event.target.checked)}/>{language==="el"?customRole.name_el:customRole.name_en}</label>)}</div>}</td><td><Badge value={row.status}/></td><td>{canManagePrivilegedRoles&&row.id!==user.id&&!row.bootstrap_owner&&<button className="text-link" data-testid={'user-permissions-'+row.id} onClick={()=>setPermissionTarget(row)}>{language==='el'?'Δικαιώματα':'Permissions'}</button>}{row.id!==user.id&&<button className="text-link" data-testid={'user-toggle-'+row.id} onClick={()=>setConfirm(row)}>{t(row.status==='active'?'revoke':'enabled')}</button>}</td></>:<><td><DateText value={row.created_at}/></td><td>{row.actor_name}</td><td>{row.action}</td><td className="mono">{row.entity_id?.slice(0,8)||'—'}</td></>}</tr>)}</tbody></table></div>:<Empty/>}
   </div>
  </div>
  {roleConfirmation.dialog}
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
 const[rows,setRows]=useState<any[]>([]),[target,setTarget]=useState<any>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[showResolved,setShowResolved]=useState(false);
 const alertRequestInFlight=useRef(false);
 const load=async(reportError=false)=>{
  if(alertRequestInFlight.current)return;
  alertRequestInFlight.current=true;
  try{setRows(await api('/admin/operational-alerts'));}
  catch(exception){if(reportError)error(exception);}
  finally{alertRequestInFlight.current=false;}
 };
 useResourceEffect(()=>{let active=true;void load(true);const timer=window.setInterval(()=>{
  if(active&&document.visibilityState!=='hidden')void load();
 },30000);return()=>{active=false;window.clearInterval(timer);};},[]);
 const acknowledge=async(event:React.FormEvent)=>{event.preventDefault();if(!target)return;setBusy(true);try{await api(`/admin/operational-alerts/${target.id}/acknowledge`,'POST',{reason});setTarget(null);setReason('');await load();}catch(exception){error(exception);}finally{setBusy(false);}};
 const text=(en:string,el:string)=>language==='el'?el:en;
 const activeAlerts=rows.filter(row=>row.status==='open'||row.status==='acknowledged');
 const resolvedAlerts=rows.filter(row=>row.status==='resolved');
 const displayedAlerts=showResolved?resolvedAlerts:activeAlerts;
 return <>
  <OperationalHealth/>
  <section className="detail-section" data-testid="operations-alerts">
   <header><div><h2>{text('Operational alerts','Ειδοποιήσεις λειτουργίας')}</h2><p>{text('API errors, authentication anomalies, payment webhooks and work queues are checked every 30 seconds.','Τα σφάλματα API, οι ασυνήθιστες αποτυχίες σύνδεσης, οι ειδοποιήσεις πληρωμών και οι ουρές εργασιών ελέγχονται κάθε 30 δευτερόλεπτα.')}</p></div><Button variant="secondary small" data-testid="refresh-operations-alerts" onClick={()=>{void load(true);}}>{text('Refresh','Ανανέωση')}</Button></header>
   <nav className="operational-alert-filters" aria-label={text('Alert status','Κατάσταση ειδοποιήσεων')}>
    <Button type="button" variant={showResolved?'secondary small':'small'} data-testid="operations-active-alerts" onClick={()=>setShowResolved(false)}>{text('Active','Ενεργές')} ({activeAlerts.length})</Button>
    <Button type="button" variant={showResolved?'small':'secondary small'} data-testid="operations-resolved-alerts" onClick={()=>setShowResolved(true)}>{text('Resolved','Επιλυμένες')} ({resolvedAlerts.length})</Button>
   </nav>
   {displayedAlerts.length?<div className="operations-alert-list">{displayedAlerts.map(alert=><article className="detail-section" key={alert.id} data-testid={`operations-alert-${alert.alert_key}`}>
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
