import React,{useMemo,useState} from 'react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Empty,Field,FormActions,Modal,Notice,SearchInput} from './Elements';
import {InlineError} from './InlineError';
import './user-permission-overrides.css';

type Props={target:any;onClose:()=>void;onSaved:()=>void};

export default function UserPermissionOverrides({target,onClose,onSaved}:Props){
 const{language,error}=useApp();const el=language==='el';const t=(en:string,elText:string)=>el?elText:en;
 const[data,setData]=useState<any>(null),[grants,setGrants]=useState<string[]>([]),[denials,setDenials]=useState<string[]>([]),[reason,setReason]=useState(''),[search,setSearch]=useState(''),[failure,setFailure]=useState<any>(null),[busy,setBusy]=useState(false);
 useResourceEffect(()=>{api(`/admin/users/${encodeURIComponent(target.id)}/permission-overrides`).then(value=>{setData(value);setGrants(value.grants||[]);setDenials(value.denials||[]);setFailure(null);}).catch(setFailure);},[target.id]);
 const rows=useMemo(()=>{const query=search.trim().toLowerCase();return(data?.permission_catalog||[]).filter((row:any)=>!query||row.permission.toLowerCase().includes(query)||row.roles.some((role:string)=>role.toLowerCase().includes(query)));},[data,search]);
 const setMode=(permission:string,mode:string)=>{
  setGrants(current=>mode==='grant'?[...new Set([...current,permission])]:current.filter(value=>value!==permission));
  setDenials(current=>mode==='deny'?[...new Set([...current,permission])]:current.filter(value=>value!==permission));
 };
 const save=async(event:React.FormEvent)=>{event.preventDefault();if(!data||reason.trim().length<5)return;setBusy(true);try{
  await api(`/admin/users/${encodeURIComponent(target.id)}/permission-overrides`,'PUT',{security_version:data.security_version,grants,denials,reason:reason.trim()});
  toast.success(t('Direct permissions saved. The user must sign in again.','Αποθηκεύτηκαν τα άμεσα δικαιώματα. Ο χρήστης πρέπει να συνδεθεί ξανά.'));
  onSaved();onClose();
 }catch(e){setFailure(e);error(e);}finally{setBusy(false);}};
 return <Modal open onClose={onClose} title={t('Direct permissions','Άμεσα δικαιώματα')} description={`${target.name} · ${target.roles.join(', ')}`}>
  <div className="user-permission-editor" data-testid="user-permission-editor">
   <Notice>{t('Role capabilities stay managed by the server. Direct grants and denials override those defaults. Saving revokes the user’s sessions. Changes are audited with your reason.','Οι δυνατότητες ρόλων εξακολουθούν να ορίζονται από τον διακομιστή. Οι άμεσες παραχωρήσεις και αρνήσεις υπερισχύουν των προεπιλογών. Η αποθήκευση ανακαλεί τις συνεδρίες του χρήστη. Οι αλλαγές καταγράφονται μαζί με την αιτιολογία.')}</Notice>
   <InlineError id="user-permission-error" error={failure}/>
   {!data?<div className="user-permission-loading" data-testid="permission-editor-loading">{t('Loading permission catalog…','Φόρτωση καταλόγου δικαιωμάτων…')}</div>:<form onSubmit={save}>
    <SearchInput value={search} onChange={setSearch} placeholder={t('Filter permissions or roles','Φιλτράρισμα δικαιωμάτων ή ρόλων')}/>
    {rows.length?<div className="user-permission-table-wrap"><table className="user-permission-table"><thead><tr><th>{t('Permission','Δικαίωμα')}</th><th>{t('Role defaults','Προεπιλογές ρόλων')}</th><th>{t('User override','Εξαίρεση χρήστη')}</th></tr></thead><tbody>{rows.map((row:any)=>{
     const roleSources=row.roles.filter((role:string)=>data.roles.includes(role));
     const mode=denials.includes(row.permission)?'deny':grants.includes(row.permission)?'grant':'inherit';
     return <tr key={row.permission} data-testid={`permission-override-${row.permission}`}>
      <th scope="row"><code>{row.permission}</code>{row.legacy&&<small>{t('Legacy permission','Παλιό δικαίωμα')}</small>}</th>
      <td>{roleSources.length?roleSources.map((role:string)=><code className="permission-role" key={role}>{role}</code>):<span className="permission-muted">{t('Not granted by assigned roles','Δεν παρέχεται από τους ρόλους')}</span>}</td>
      <td><select aria-label={`${t('Override for','Εξαίρεση για')} ${row.permission}`} data-testid={`permission-mode-${row.permission}`} value={mode} disabled={!row.can_override} onChange={event=>setMode(row.permission,event.target.value)}><option value="inherit">{t('Use role defaults','Χρήση προεπιλογών ρόλων')}</option><option value="grant">{t('Grant directly','Άμεση παραχώρηση')}</option><option value="deny">{t('Deny explicitly','Ρητή άρνηση')}</option></select>{!row.can_override&&<small>{t('Unavailable for this account type','Μη διαθέσιμο για αυτόν τον τύπο λογαριασμού')}</small>}</td>
     </tr>;
    })}</tbody></table></div>:<Empty title={t('No matching permissions.','Δεν βρέθηκαν αντίστοιχα δικαιώματα.')}/>}
    <Field label={t('Reason for this access change','Αιτιολογία αλλαγής πρόσβασης')} hint={t('Required for the audit trail. At least 5 characters.','Απαιτείται για το ιστορικό ελέγχου. Τουλάχιστον 5 χαρακτήρες.')}><textarea data-testid="permission-change-reason" required minLength={5} maxLength={500} value={reason} onChange={event=>setReason(event.target.value)}/></Field>
    <FormActions busy={busy} onClose={onClose}/>
   </form>}
  </div>
 </Modal>;
}
