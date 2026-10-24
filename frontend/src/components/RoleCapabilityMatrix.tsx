import React,{useMemo,useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Empty,Field,Notice} from './Elements';
import {InlineError} from './InlineError';
import './role-capability-matrix.css';

export default function RoleCapabilityMatrix(){
 const{language}=useApp();const el=language==='el';const t=(en:string,elText:string)=>el?elText:en;
 const[data,setData]=useState<any>(null),[failure,setFailure]=useState<any>(null),[filter,setFilter]=useState('');
 useResourceEffect(()=>{api('/admin/role-capabilities').then((value:any)=>{setData(value);setFailure(null);}).catch(setFailure);},[]);
 const roles=useMemo(()=>{const q=filter.trim().toLowerCase();return(data?.roles||[]).map((item:any)=>({...item,visible_permissions:item.permissions.filter((permission:string)=>!q||permission.toLowerCase().includes(q)||item.role.includes(q))})).filter((item:any)=>item.visible_permissions.length>0);},[data,filter]);
 return <section className="role-capability-matrix" data-testid="role-capability-matrix">
  <div className="section-heading"><div><h2>{t('Role capabilities','Δικαιώματα ρόλων')}</h2><p>{t('Read-only view of the server-defined capability bundles.','Προβολή μόνο ανάγνωσης των δυνατοτήτων που ορίζονται στον διακομιστή.')}</p></div></div>
  <Notice>{t('This shows role defaults. User-specific grants or denials, where configured, can change effective access. The Remote Accountant role is an exception: the server limits it to finance and POS read access even when other roles or grants are present. Navigation visibility does not change server authorization.','Εμφανίζονται τα προεπιλεγμένα δικαιώματα ρόλων. Ειδικές παραχωρήσεις ή αρνήσεις για χρήστες, όπου έχουν ρυθμιστεί, μπορούν να αλλάξουν την πραγματική πρόσβαση. Ο ρόλος Εξωτερικός Λογιστής αποτελεί εξαίρεση: ο διακομιστής περιορίζει την πρόσβαση μόνο σε ανάγνωση για οικονομικά και POS ακόμη και όταν υπάρχουν άλλοι ρόλοι ή παραχωρήσεις. Η ορατότητα της πλοήγησης δεν αλλάζει την εξουσιοδότηση του διακομιστή.')}</Notice>
  <InlineError id="role-capability-error" error={failure}/>
  <Field label={t('Filter capabilities','Φιλτράρισμα δικαιωμάτων')}><input type="search" value={filter} onChange={event=>setFilter(event.target.value)} placeholder={t('Search a permission or role','Αναζήτηση δικαιώματος ή ρόλου')} data-testid="role-capability-filter"/></Field>
  {roles.length?<div className="table-wrap"><table><thead><tr><th>{t('Role','Ρόλος')}</th><th>{t('Capabilities','Δυνατότητες')}</th></tr></thead><tbody>{roles.map((item:any)=><tr key={item.role} data-testid={`role-capability-${item.role}`}><th scope="row"><code>{item.role}</code><small>{item.visible_permissions.length}/{item.permissions.length}</small></th><td><div className="role-capability-tags">{item.visible_permissions.map((permission:string)=><code className="role-capability-tag" key={permission}>{permission}</code>)}</div></td></tr>)}</tbody></table></div>:<Empty title={t('No matching capabilities.','Δεν βρέθηκαν αντίστοιχα δικαιώματα.')}/>}
 </section>;
}
