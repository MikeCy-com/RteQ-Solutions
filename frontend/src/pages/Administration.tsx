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

export default function Administration(){
 const{t,error,user,language}=useApp();const[params,setParams]=useSearchParams();const tab=params.get('tab')||'security';
 const canManagePrivilegedRoles=user.roles.includes('super_admin');
 const[cap,setCap]=useState<any>(null),[ai,setAi]=useState<any>(null),[rows,setRows]=useState<any[]>([]),[confirm,setConfirm]=useState<any>(null);
 const tabs=['security','users','audit','integrations',...(canManagePrivilegedRoles?['role_capabilities']:[]),...(user.permissions.includes('tuning.promotions.manage')?['loyalty']:[]),...(user.permissions.includes('settings.write')?['email_outbox','ai_outbox','file_scans','file_retention']:[])];
 useResourceEffect(()=>{api('/capabilities').then(setCap).catch(error);api('/ai/status').then(setAi).catch(error);},[]);
 const load=()=>{if(tab==='audit')api('/admin/audit').then(setRows).catch(error);if(tab==='users')api('/admin/users').then(setRows).catch(error);};
 useResourceEffect(()=>{setRows([]);load();},[tab]);
 const changeSalesRole=async(row:any,role:string)=>{try{const roles=row.roles.filter((r:string)=>!['sales_manager','sales_rep'].includes(r));if(role)roles.push(role);await api(`/admin/users/${row.id}/roles`,'PATCH',{roles});toast.success(t('saved'));load();}catch(e){error(e);}};
 const changeTuningRole=async(row:any,role:string,granted:boolean)=>{try{const roles=granted?[...new Set([...row.roles,role])]:row.roles.filter((r:string)=>r!==role);await api(`/admin/users/${row.id}/roles`,'PATCH',{roles});toast.success(t('saved'));load();}catch(e){error(e);}};
 const changePricingAccess=async(row:any,granted:boolean)=>{try{await api(`/admin/users/${row.id}/permissions`,'PATCH',{permission:'tuning.pricing.manage',granted});toast.success(t('saved'));load();}catch(e){error(e);}};
 return <><PageHeading title={t('settings')} subtitle={t('settings_subtitle')}/><Tabs items={tabs.map(k=>({id:k,label:k==='role_capabilities'?(language==='el'?'Δικαιώματα ρόλων':'Role capabilities'):k==='loyalty'?(language==='el'?'Πόντοι επιβράβευσης':'Loyalty points'):k==='ai_outbox'?(language==='el'?'Ουρά AI':'AI outbox'):k==='file_scans'?(language==='el'?'Έλεγχος αρχείων':'File scans'):k==='file_retention'?(language==='el'?'Διατήρηση αρχείων':'File retention'):t(k)}))} value={tab} onChange={x=>setParams({tab:x})}/>
 {tab==='security'?<><div className="security-banner"><ShieldCheck size={36}/><div><h2 data-testid="mfa-security-title">{t('mfa_enabled')}</h2><p data-testid="security-owner">{user.email}</p></div><Check size={22}/></div><Sessions/><section className="detail-section"><h2>{t('launch_gates')}</h2><Notice>{t('financial_gate')}</Notice><Notice>{t('remote_unavailable')}</Notice><Notice>{t('email_gate')}</Notice></section></>:
 tab==='integrations'?<div className="integration-grid">
  <article className="rteq-ai-integration" data-testid="integration-rteq-ai-assistant"><div className="integration-icon"><BrainCircuit size={25}/></div><h3>RTEQ AI Assistant</h3><Badge value={ai?.enabled?'active':'inactive'}/><p>{t('knowledge_review_note')}</p><div><Link className="btn secondary small" data-testid="integration-open-rteq-ai" to={AI_ADMIN_ROOT}>{t('ai_open_assistant')}<ArrowUpRight size={15}/></Link>{user.permissions.includes('ai.manage')&&<Link className="text-link" data-testid="integration-ai-provider-settings" to={AI_PROVIDER_SETTINGS}><Settings2 size={14}/>{t('ai_provider_settings')}</Link>}<Link className="text-link" data-testid="integration-ai-knowledge-base" to={KNOWLEDGE_BASE}><BookOpen size={14}/>{t('knowledge_open_library')}</Link></div></article>
  {[{name:'MongoDB transactions',on:cap?.transactions},{name:'Private object storage',on:cap?.private_storage},{name:'Malware scanner',on:cap?.scanner},{name:'TeamViewer',on:cap?.remote},{name:'Card payments',on:cap?.card_payments},{name:'Email',on:cap?.email}].map(x=><article key={x.name} data-testid={`integration-${x.name.toLowerCase().replaceAll(' ','-')}`}><div className="integration-icon"><LockKeyhole size={22}/></div><h3>{x.name}</h3><Badge value={x.on?'active':'pending'}/></article>)}
 </div>:tab==='role_capabilities'?(canManagePrivilegedRoles?<RoleCapabilityMatrix/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='loyalty'?(user.permissions.includes('tuning.promotions.manage')?<LoyaltyProgramSettings/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='email_outbox'?(user.permissions.includes('settings.write')?<EmailOutbox/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='ai_outbox'?(user.permissions.includes('settings.write')?<AiOutboxReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='file_scans'?(user.permissions.includes('settings.write')?<FileScanReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):tab==='file_retention'?(user.permissions.includes('settings.write')?<FileRetentionReview/>:<Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>):rows.length?<div className="table-wrap"><table><thead><tr>{(tab==='users'?['name','email','role','sales_access','module_access','status','actions']:['date','name','activity','reference']).map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} data-testid={`${tab}-row-${r.id}`}>{tab==='users'?<><td>{r.name}</td><td>{r.email}</td><td>{r.roles.join(', ')}</td><td><select aria-label={`Sales role for ${r.name}`} data-testid={`sales-role-${r.id}`} value={r.roles.find((x:string)=>['sales_manager','sales_rep'].includes(x))||''} disabled={r.id===user.id||r.bootstrap_owner} onChange={e=>changeSalesRole(r,e.target.value)}><option value="">{t('none')}</option><option value="sales_manager">{t('sales_manager')}</option><option value="sales_rep">{t('sales_rep')}</option></select></td><td><div className="role-checks" aria-label={`Module roles for ${r.name}`}>{MODULE_ROLE_OPTIONS.map(({role,label})=><label key={role}><input type="checkbox" data-testid={`module-role-${role}-${r.id}`} checked={r.roles.includes(role)} disabled={r.id===user.id||r.bootstrap_owner||(SUPER_ADMIN_CONTROLLED_ROLES.has(role)&&!canManagePrivilegedRoles)} onChange={e=>changeTuningRole(r,role,e.target.checked)}/>{t(label)}</label>)}</div>{r.roles.includes('catalogue_manager')&&<label className="permission-toggle"><input type="checkbox" aria-label={`Allow pricing management for ${r.name}`} data-testid={`pricing-permission-${r.id}`} checked={r.permissions?.includes('tuning.pricing.manage')||false} disabled={r.id===user.id||r.bootstrap_owner} onChange={e=>changePricingAccess(r,e.target.checked)}/>{t('tuning_pricing_access')}</label>}</td><td><Badge value={r.status}/></td><td>{r.id!==user.id&&<button className="text-link" data-testid={`user-toggle-${r.id}`} onClick={()=>setConfirm(r)}>{t(r.status==='active'?'revoke':'enabled')}</button>}</td></>:<><td><DateText value={r.created_at}/></td><td>{r.actor_name}</td><td>{r.action}</td><td className="mono">{r.entity_id?.slice(0,8)||'—'}</td></>}</tr>)}</tbody></table></div>:<Empty/>}
 <Modal open={!!confirm} onClose={()=>setConfirm(null)} title={t('confirm_action')} description={t('confirm_text')}><p data-testid="user-change-target">{confirm?.email}</p><div className="form-actions"><Button variant="secondary" data-testid="user-change-cancel" onClick={()=>setConfirm(null)}>{t('cancel')}</Button><Button data-testid="user-change-confirm" onClick={async()=>{try{await api(`/admin/users/${confirm.id}`,'PATCH',{status:confirm.status==='active'?'disabled':'active'});setConfirm(null);load();toast.success(t('saved'));}catch(e){error(e);}}}>{t('continue')}</Button></div></Modal></>;
}

function Sessions(){const{t,error}=useApp();const[rows,setRows]=useState<any[]>([]);const load=()=>api('/auth/sessions').then(setRows).catch(error);useResourceEffect(()=>{load();},[]);return <section className="detail-section"><h2>{t('active_sessions')}</h2>{rows.map(s=><div className="session-row" key={s.id} data-testid={`session-${s.id}`}><ShieldCheck size={21}/><div><strong>{s.current?t('current_session'):t('active_sessions')}</strong><small><DateText value={s.created_at}/></small></div>{!s.current&&<Button variant="secondary small" data-testid={`revoke-session-${s.id}`} onClick={async()=>{try{await api('/auth/sessions/'+s.id,'DELETE');load();}catch(e){error(e);}}}>{t('revoke')}</Button>}</div>)}</section>;}
