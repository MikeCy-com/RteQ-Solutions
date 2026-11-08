import '../portal-invitations.css';
import React,{useState} from 'react';
import {ExternalLink,MailPlus,Download,RefreshCcw,ShieldCheck} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Badge} from './Elements';
import {InlineError} from './InlineError';

export function PortalInvitationSettings(){
 const{language,user}=useApp(),el=language==='el';
 const[settings,setSettings]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState<any>(null);
 const refresh=()=>api('/admin/customer-invitations/settings').then(setSettings).catch(setError);
 useResourceEffect(()=>{refresh();},[]);
 const canEdit=user.roles.includes('super_admin');
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setError(null);
  try{setSettings(await api('/admin/customer-invitations/settings','PUT',{
   enabled:settings.enabled,expiry_hours:Number(settings.expiry_hours),max_bulk:Number(settings.max_bulk)}));
   toast.success(el?'Οι ρυθμίσεις αποθηκεύτηκαν':'Invitation settings saved');}
  catch(e){setError(e);}finally{setBusy(false);}
 };
 return <section className="detail-section" data-testid="invitation-policy-settings">
  <header><h2><MailPlus size={20}/>{el?'Προσκλήσεις πελατών':'Customer portal invitations'}</h2>
   <p>{el?'Ασφαλής ενεργοποίηση για ήδη εισαγόμενες επιχειρήσεις και πελάτες, χωρίς δημιουργία νέας καρτέλας.':'Invite existing imported business/customer records without creating duplicate CRM entries.'}</p></header>
  <InlineError error={error} id="invitation-policy-error"/>
  {settings&&<form onSubmit={save} className="c360-settings-form">
   <p data-testid="invitation-smtp-state"><strong>{el?'Αποστολή email':'Email delivery'}:</strong> {settings.smtp_ready?(el?'Ενεργή':'Configured'):(el?'Δεν έχει ρυθμιστεί SMTP':'SMTP not configured — invites disabled until configured')}</p>
   <label className="checkbox-label"><input type="checkbox" checked={!!settings.enabled} disabled={!canEdit}
    onChange={e=>setSettings({...settings,enabled:e.target.checked})} data-testid="invitation-policy-enabled"/>
    {el?'Ενεργοποίηση προσκλήσεων':'Enable invitation sending'}</label>
   <Field label={el?'Διάρκεια συνδέσμου (ώρες)':'Invitation link lifetime (hours)'}>
    <input type="number" min={24} max={168} required disabled={!canEdit} value={settings.expiry_hours}
     onChange={e=>setSettings({...settings,expiry_hours:Number(e.target.value)})} data-testid="invitation-policy-hours"/></Field>
   <Field label={el?'Μέγιστος αριθμός ανά παρτίδα':'Maximum recipients per batch'}>
    <input type="number" min={1} max={25} required disabled={!canEdit} value={settings.max_bulk}
     onChange={e=>setSettings({...settings,max_bulk:Number(e.target.value)})} data-testid="invitation-policy-batch"/></Field>
   {canEdit&&<Button disabled={busy} data-testid="invitation-policy-save">{el?'Αποθήκευση':'Save policy'}</Button>}
   <p>{el?'Κάθε πρόσκληση έχει διαφορετικό σύνδεσμο, λήξη, δυνατότητα ανάκλησης και καταγραφή ενεργειών.':'Each invitation has a unique single-use link, expiry, revocation and audit trail. The recipient chooses their password; the login email is the username.'}</p>
  </form>}
 </section>;
}

const CHANNELS=['pos_windows','technician_android','technician_ios'] as const;
const LABELS:any={
 pos_windows:{en:'RTEQ POS · Windows',el:'RTEQ POS · Windows'},
 technician_android:{en:'Technician app · Android',el:'Εφαρμογή τεχνικού · Android'},
 technician_ios:{en:'Technician app · iOS',el:'Εφαρμογή τεχνικού · iOS'}
};
export function SoftwareDistributionSettings({compact=false}:{compact?:boolean}){
 const{language,user}=useApp(),el=language==='el';
 const[settings,setSettings]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState<any>(null);
 const editable=user.roles.includes('super_admin');
 const load=()=>api('/admin/software-distribution').then(setSettings).catch(setError);
 useResourceEffect(()=>{load();},[]);
 const change=(key:string,field:string,value:any)=>setSettings((s:any)=>({...s,[key]:{...s[key],[field]:value}}));
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setError(null);
  try{setSettings(await api('/admin/software-distribution','PUT',settings));
   toast.success(el?'Οι σύνδεσμοι εγκατάστασης ενημερώθηκαν.':'Software release settings updated.');}
  catch(e){setError(e);}finally{setBusy(false);}
 };
 return <section className="detail-section" data-testid="software-distribution-settings">
  <header><h2><Download size={20}/>{el?'Εγκατάσταση εφαρμογών RTEQ':'Install RTEQ applications'}</h2>
   <p>{el?'Εγκεκριμένοι σύνδεσμοι λήψης για POS και εφαρμογές τεχνικών. Ένας κώδικας εφαρμογής δεν είναι αρχείο εγκατάστασης.':'Manage verified download links for desktop POS and technician applications. Source code is not an installer.'}</p>
   <Button type="button" variant="secondary small" onClick={load}><RefreshCcw size={15}/>{el?'Ανανέωση':'Refresh'}</Button>
  </header>
  <InlineError error={error} id="software-distribution-error"/>
  {settings&&<form onSubmit={save} className="rteq-software-channels">
   {CHANNELS.map(key=>{const release=settings[key];return <article key={key} data-testid={`release-${key}`}>
    <header><strong>{LABELS[key][language]||LABELS[key].en}</strong><Badge value={release.status==='released'?'active':'inactive'}/></header>
    {release.status==='released'&&release.url?
     <a className="btn secondary small" href={release.url} target="_blank" rel="noreferrer noopener"
      data-testid={`release-download-${key}`}><Download size={15}/>{el?'Λήψη έκδοσης':'Download'} {release.version}<ExternalLink size={13}/></a>
     :<p role="status">{el?'Δεν υπάρχει εγκεκριμένη έκδοση για λήψη.':'No approved installer/app release is available for download.'}</p>}
    {editable&&<div className="software-release-fields">
     <Field label={el?'Κατάσταση':'Status'}><select data-testid={`release-status-${key}`}
      value={release.status} onChange={e=>change(key,'status',e.target.value)}>
      <option value="unavailable">{el?'Μη διαθέσιμο':'Unavailable'}</option>
      <option value="testing">{el?'Δοκιμή':'Testing'}</option>
      <option value="released">{el?'Εγκεκριμένη έκδοση':'Released'}</option>
     </select></Field>
     <Field label={el?'Έκδοση':'Version'}><input maxLength={40} value={release.version}
      onChange={e=>change(key,'version',e.target.value)} data-testid={`release-version-${key}`}/></Field>
     <Field label={el?'Επαληθευμένος σύνδεσμος HTTPS':'Verified HTTPS installer URL'}>
      <input type="url" value={release.url} onChange={e=>change(key,'url',e.target.value)}
       placeholder="https://rteqsolutions.com/downloads/…" data-testid={`release-url-${key}`}/></Field>
     <label className="checkbox-label"><input type="checkbox" checked={!!release.signed}
      onChange={e=>change(key,'signed',e.target.checked)}/>{el?'Υπογεγραμμένη εφαρμογή':'Package is signed'}</label>
     <label className="checkbox-label"><input type="checkbox" checked={!!release.verified}
      onChange={e=>change(key,'verified',e.target.checked)}/>{el?'Επαληθευμένες δοκιμές συσκευών':'Device and installation tests passed'}</label>
     <Field label="Release notes (EN)"><textarea value={release.notes_en} maxLength={800}
      onChange={e=>change(key,'notes_en',e.target.value)}/></Field>
     <Field label="Σημειώσεις έκδοσης (EL)"><textarea value={release.notes_el} maxLength={800}
      onChange={e=>change(key,'notes_el',e.target.value)}/></Field>
    </div>}
    <p><ShieldCheck size={14}/> {el?'Μόνο σύνδεσμοι από επαληθευμένους διακομιστές RTEQ ή επίσημη έκδοση GitHub.':'Only official RTEQ HTTPS hosts or verified RTEQ GitHub release links.'}</p>
   </article>})}
   {editable&&<Button type="submit" disabled={busy} data-testid="release-save-settings">{el?'Αποθήκευση συνδέσμων':'Save installation links'}</Button>}
  </form>}
 </section>;
}
