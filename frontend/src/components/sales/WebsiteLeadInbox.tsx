import React,{useState} from 'react';
import {ArrowRight,Globe2,Plus} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,DateText,Empty,Field,FormActions,Modal} from '../Elements';
import {websiteLeadConversionDraft,websiteLeadConversionPayload} from '../../website-lead';

type Props={owners:any[];defaultOwnerId:string;language:string;onConverted:()=>void};

export default function WebsiteLeadInbox({owners,defaultOwnerId,language,onConverted}:Props){
 const{error}=useApp();
 const[rows,setRows]=useState<any[]>([]),[selected,setSelected]=useState<any>(null),[form,setForm]=useState<any>(null),[busy,setBusy]=useState(false);
 const greek=language==='el',load=()=>api('/sales/website-enquiries').then(setRows).catch(error);
 useResourceEffect(()=>{load();},[]);
 const open=(row:any)=>{setSelected(row);setForm(websiteLeadConversionDraft(row,defaultOwnerId));};
 const convert=async(e:React.FormEvent)=>{
  e.preventDefault();if(!selected||!form)return;setBusy(true);
  try{
   await api(`/sales/website-enquiries/${selected.id}/convert`,'POST',websiteLeadConversionPayload(form));
   setSelected(null);setForm(null);await load();onConverted();toast.success(greek?'Η ευκαιρία δημιουργήθηκε.':'Opportunity created.');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <>
  <section className="sales-website-leads" data-testid="sales-website-leads">
   <header><div><h2><Globe2 size={17}/>{greek?'Ερωτήματα ιστοτόπου':'Website enquiries'}</h2>
    <p>{greek?'Ελέγξτε τα δημόσια αιτήματα και μετατρέψτε τα κατάλληλα σε ευκαιρίες πωλήσεων.':'Review public enquiries and convert suitable ones into Sales opportunities.'}</p></div>
    <span data-testid="sales-website-lead-count">{rows.length}</span>
   </header>
   {rows.length? <div className="sales-website-lead-list">{rows.map(row=><article key={row.id} data-testid={`website-lead-${row.id}`}>
    <div className="sales-website-lead-main"><strong>{row.subject}</strong><small>{row.name} · {row.email} · <DateText value={row.created_at}/></small><p>{row.message}</p></div>
    <Button variant="secondary small" data-testid={`convert-website-lead-${row.id}`} onClick={()=>open(row)}><Plus size={14}/>{greek?'Μετατροπή σε ευκαιρία':'Convert to opportunity'}</Button>
   </article>)}</div>:<Empty title={greek?'Δεν υπάρχουν νέα ερωτήματα':'No new website enquiries'} detail={greek?'Τα ερωτήματα θα εμφανιστούν εδώ για έλεγχο από την ομάδα πωλήσεων.':'New public contact requests will appear here for Sales review.'}/>}
  </section>
  <Modal open={!!selected} onClose={()=>{setSelected(null);setForm(null);}} title={greek?'Μετατροπή ερωτήματος σε ευκαιρία':'Convert enquiry to opportunity'} description={selected?.email}>
   {selected&&form&&<form onSubmit={convert}>
    <div className="sales-website-lead-source"><strong>{selected.subject}</strong><p>{selected.message}</p></div>
    <Field label={greek?'Τίτλος ευκαιρίας':'Opportunity title'}><input required minLength={3} maxLength={200} data-testid="website-lead-title" value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></Field>
    <Field label={greek?'Επωνυμία / όνομα υποψήφιου':'Organization / lead name'}><input required maxLength={200} data-testid="website-lead-company" value={form.company_name} onChange={e=>setForm({...form,company_name:e.target.value})}/></Field>
    <Field label={greek?'Υπεύθυνος πωλήσεων':'Sales owner'}><select required data-testid="website-lead-owner" value={form.owner_user_id} onChange={e=>setForm({...form,owner_user_id:e.target.value})}>
     <option value="">—</option>{owners.map(owner=><option key={owner.id} value={owner.id}>{owner.name}</option>)}
    </select></Field>
    <div className="sales-form-grid"><Field label={greek?'Προτεραιότητα':'Priority'}><select data-testid="website-lead-priority" value={form.priority} onChange={e=>setForm({...form,priority:e.target.value})}><option value="low">{greek?'Χαμηλή':'Low'}</option><option value="normal">{greek?'Κανονική':'Normal'}</option><option value="high">{greek?'Υψηλή':'High'}</option></select></Field>
     <Field label={greek?'Επόμενη ενέργεια':'Next action'}><input maxLength={1000} data-testid="website-lead-next-action" value={form.next_action} onChange={e=>setForm({...form,next_action:e.target.value})}/></Field></div>
    <p className="sales-website-lead-footnote">{greek?'Η ευκαιρία θα χρησιμοποιήσει την πηγή Ιστότοπος, μηδενική εκτίμηση αξίας και το νόμισμα πωλήσεων. Δεν δημιουργείται αυτόματα πελάτης ή παραγγελία.':'The opportunity is marked Website, starts with a zero estimate in the configured Sales currency, and does not create a customer or order.'}</p>
    <FormActions busy={busy} onClose={()=>{setSelected(null);setForm(null);}}/>
   </form>}
  </Modal>
 </>;
}
