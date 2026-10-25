import React,{useMemo,useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Empty,Field,FormActions,Modal,Notice} from './Elements';
import {InlineError} from './InlineError';
import './role-capability-matrix.css';

export default function RoleCapabilityMatrix(){
 const{language}=useApp();const el=language==='el';const t=(en:string,elText:string)=>el?elText:en;
 const[data,setData]=useState<any>(null),[failure,setFailure]=useState<any>(null),[filter,setFilter]=useState(''),[editing,setEditing]=useState<any>(null),[draft,setDraft]=useState<string[]>([]),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[reload,setReload]=useState(0);
 useResourceEffect(()=>{api('/admin/role-capabilities').then((value:any)=>{setData(value);setFailure(null);}).catch(setFailure);},[reload]);
 const roles=useMemo(()=>{const q=filter.trim().toLowerCase();return(data?.roles||[]).map((item:any)=>({...item,visible_permissions:item.permissions.filter((permission:string)=>!q||permission.toLowerCase().includes(q)||item.role.includes(q))})).filter((item:any)=>item.visible_permissions.length>0);},[data,filter]);
 const openEditor=(role:any)=>{setEditing(role);setDraft(role.permissions.slice());setReason('');setFailure(null);};
 const closeEditor=()=>{if(!busy){setEditing(null);setReason('');}};
 const togglePermission=(permission:string)=>setDraft(current=>current.includes(permission)?current.filter(value=>value!==permission):[...current,permission]);
 const saveRole=async(event:React.FormEvent)=>{
  event.preventDefault();if(!editing)return;setBusy(true);setFailure(null);
  try{await api(`/admin/role-capabilities/${encodeURIComponent(editing.role)}`,'PUT',{record_version:editing.record_version,permissions:draft.slice().sort(),reason:reason.trim()});setEditing(null);setReason('');setReload(value=>value+1);}
  catch(exception){setFailure(exception);}finally{setBusy(false);}
 };
 const permissionSearch=filter.trim().toLowerCase();
 const editorPermissions=(editing?.allowed_permissions||[]).filter((permission:string)=>!permissionSearch||permission.toLowerCase().includes(permissionSearch));
 return <section className="role-capability-matrix" data-testid="role-capability-matrix">
  <div className="section-heading"><div><h2>{t('Role capabilities','Δικαιώματα ρόλων')}</h2><p>{t('Edit the shared capability bundle for each eligible staff role.','Επεξεργαστείτε το κοινό σύνολο δικαιωμάτων για κάθε επιλέξιμο ρόλο προσωπικού.')}</p></div></div>
  <Notice>{t('A change applies to every user with that role and revokes their active sessions. Changes require a Super Admin MFA session and an audit reason. You can remove capabilities from the role’s approved set; adding capabilities from another role is blocked. Super Admin, Admin, customer, dealer and Remote Accountant bundles are locked. User-specific grants and denials still apply.','Η αλλαγή ισχύει για όλους τους χρήστες με αυτόν τον ρόλο και ανακαλεί τις ενεργές συνεδρίες τους. Απαιτείται συνεδρία Super Admin με MFA και αιτιολογία ελέγχου. Μπορείτε να αφαιρέσετε δικαιώματα από το εγκεκριμένο σύνολο του ρόλου· η προσθήκη δικαιωμάτων από άλλον ρόλο αποκλείεται. Τα σύνολα Super Admin, Admin, πελάτη, συνεργάτη και Εξωτερικού Λογιστή είναι κλειδωμένα. Εξακολουθούν να ισχύουν οι ατομικές παραχωρήσεις και αρνήσεις.')}</Notice>
  <InlineError id="role-capability-error" error={failure}/>
  <Field label={t('Filter capabilities','Φιλτράρισμα δικαιωμάτων')}><input type="search" value={filter} onChange={event=>setFilter(event.target.value)} placeholder={t('Search a permission or role','Αναζήτηση δικαιώματος ή ρόλου')} data-testid="role-capability-filter"/></Field>
  {roles.length?<div className="table-wrap"><table><thead><tr><th>{t('Role','Ρόλος')}</th><th>{t('Capabilities','Δυνατότητες')}</th><th>{t('Actions','Ενέργειες')}</th></tr></thead><tbody>{roles.map((item:any)=><tr key={item.role} data-testid={`role-capability-${item.role}`}><th scope="row"><code>{item.role}</code><small>{item.visible_permissions.length}/{item.permissions.length}</small></th><td><div className="role-capability-tags">{item.visible_permissions.map((permission:string)=><code className="role-capability-tag" key={permission}>{permission}</code>)}</div></td><td>{item.editable?<Button type="button" variant="secondary small" data-testid={`role-capability-edit-${item.role}`} onClick={()=>openEditor(item)}>{t('Edit role','Επεξεργασία ρόλου')}</Button>:<small>{t('System locked','Κλειδωμένος ρόλος συστήματος')}</small>}</td></tr>)}</tbody></table></div>:<Empty title={t('No matching capabilities.','Δεν βρέθηκαν αντίστοιχα δικαιώματα.')}/>}
  {editing&&<Modal open onClose={closeEditor} title={`${t('Edit role capabilities','Επεξεργασία δικαιωμάτων ρόλου')}: ${editing.role}`} description={t('Choose the shared permission set from this role’s approved capabilities.','Επιλέξτε το κοινό σύνολο δικαιωμάτων από τις εγκεκριμένες δυνατότητες αυτού του ρόλου.')}>
   <form onSubmit={saveRole} data-testid="role-capability-editor"><div className="role-capability-editor-toolbar"><span>{draft.length} {t('capabilities selected','δικαιώματα επιλεγμένα')}</span><Button type="button" variant="secondary small" data-testid="role-capability-restore-defaults" onClick={()=>setDraft(editing.default_permissions.slice())}>{t('Restore defaults','Επαναφορά προεπιλογών')}</Button></div>
    <div className="role-capability-editor-list" data-testid="role-capability-editor-list">{editorPermissions.map((permission:string)=><label key={permission}><input type="checkbox" data-testid={`role-permission-${permission}`} checked={draft.includes(permission)} onChange={()=>togglePermission(permission)}/><code>{permission}</code></label>)}</div>
    <Field label={t('Reason for this access change','Αιτιολογία αλλαγής πρόσβασης')}><textarea data-testid="role-capability-reason" required minLength={5} maxLength={500} value={reason} onChange={event=>setReason(event.target.value)}/></Field>
    <FormActions busy={busy} onClose={closeEditor}/>
   </form>
  </Modal>}
 </section>;
}
