import {useEditConfirmation} from './EditConfirmation';
import React,{useState} from 'react';
import {Check,Plus,Save} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,Notice} from './Elements';
import './support-routing.css';

const blankPolicy=()=>({name:'',category:'technical',vehicle_make_id:'',product_id:'',required_technician_skills:[] as string[],enabled:true});
const splitSkills=(value:string)=>value.split(/[,\n]/).map(item=>item.trim()).filter(Boolean);

export default function SupportRoutingRules(){
 const{t,user,error,language}=useApp();
 const[config,setConfig]=useState<any>({policies:[],vehicle_makes:[],products:[],technicians:[],skill_options:[]});
 const[policy,setPolicy]=useState<any>(null),[policySkillsText,setPolicySkillsText]=useState(''),[technicianSkillsText,setTechnicianSkillsText]=useState(''),[selectedTech,setSelectedTech]=useState(''),[techReason,setTechReason]=useState(''),[busy,setBusy]=useState(false);
 const confirmation=useEditConfirmation();
 const el=language==='el';
 const load=()=>api('/support/routing').then((data:any)=>{setConfig(data);setSelectedTech((current:string)=>{const id=current||data.technicians?.[0]?.id||'';setTechnicianSkillsText((data.technicians.find((row:any)=>row.id===id)?.technician_skills||[]).join('\n'));return id;});}).catch(error);
 useResourceEffect(()=>{load();},[user.id]);
 const editPolicy=(row?:any)=>{setPolicy(row?{...row,required_technician_skills:[...(row.required_technician_skills||[])]}:blankPolicy());setPolicySkillsText((row?.required_technician_skills||[]).join('\n'));};
 const savePolicy=async(e:React.FormEvent)=>{
  e.preventDefault();if(!policy||busy||!await confirmation.ask('save',el?'Κανόνας ανάθεσης':'Support routing rule',policy.revision))return;setBusy(true);
  const{id,...details}=policy;
  const payload={...details,vehicle_make_id:policy.vehicle_make_id||null,product_id:policy.product_id||null,required_technician_skills:splitSkills(policySkillsText)};
  try{await api(policy.id?`/support/routing-policies/${policy.id}`:'/support/routing-policies',policy.id?'PUT':'POST',payload);toast.success(t('saved'));setPolicy(null);await load();}
  catch(e){error(e);}finally{setBusy(false);}
 };
 const saveTechnician=async(e:React.FormEvent)=>{
  e.preventDefault();const tech=config.technicians.find((row:any)=>row.id===selectedTech);if(!tech||busy||!await confirmation.ask('save',tech.name||selectedTech,tech.technician_skills_revision||1))return;setBusy(true);
  try{await api(`/support/technicians/${tech.id}/skills`,'PUT',{revision:tech.technician_skills_revision||1,skills:splitSkills(technicianSkillsText),reason:confirmation.note(techReason,'update','technician skills',tech.technician_skills_revision||1)});toast.success(t('saved'));setTechReason('');await load();}
  catch(e){error(e);}finally{setBusy(false);}
 };
 const currentTech=config.technicians.find((row:any)=>row.id===selectedTech);
 return <section className="workspace-section support-routing" data-testid="support-routing-rules">{confirmation.dialog}
  <div className="section-header"><div><h2>{el?'Καθοδήγηση υποστήριξης':'Support routing'}</h2><p>{el?'Κανόνες βάσει δεξιοτήτων, προϊόντος και μάρκας οχήματος.':'Route requests by technician skills, product and vehicle make.'}</p></div><Button type="button" data-testid="support-add-routing-rule" onClick={()=>editPolicy()}><Plus size={16}/>{el?'Νέος κανόνας':'Add rule'}</Button></div>
  <div className="support-routing-grid">
   <div className="support-routing-list">
    {config.policies.length?<div className="table-wrap"><table><thead><tr><th>{el?'Κανόνας':'Rule'}</th><th>{el?'Απαιτούμενες δεξιότητες':'Required skills'}</th><th>{el?'Κατάσταση':'State'}</th><th/></tr></thead><tbody>{config.policies.map((row:any)=><tr key={row.id} data-testid={`support-route-${row.id}`}><td><strong>{row.name}</strong><small>{[row.category,config.vehicle_makes.find((item:any)=>item.id===row.vehicle_make_id)?.name,config.products.find((item:any)=>item.id===row.product_id)?.title].filter(Boolean).join(' · ')}</small></td><td>{(row.required_technician_skills||[]).join(', ')}</td><td>{row.enabled?(el?'Ενεργός':'Enabled'):(el?'Ανενεργός':'Disabled')}</td><td><Button type="button" variant="secondary" onClick={()=>editPolicy(row)}>{el?'Επεξεργασία':'Edit'}</Button></td></tr>)}</tbody></table></div>:<Notice>{el?'Δεν υπάρχουν ακόμη κανόνες. Τα αιτήματα μένουν στην ουρά υποστήριξης μέχρι να δημιουργηθεί αντιστοίχιση.':'No routing rules yet. Requests stay in the support fallback queue until a matching rule is configured.'}</Notice>}
   </div>
   <form className="support-technician-skills" onSubmit={saveTechnician}>
    <h3>{el?'Δεξιότητες τεχνικών':'Technician skills'}</h3>
    <Field label={el?'Τεχνικός':'Technician'}><select data-testid="support-skill-technician" value={selectedTech} onChange={e=>{const id=e.target.value;setSelectedTech(id);const next=config.technicians.find((row:any)=>row.id===id);setTechnicianSkillsText((next?.technician_skills||[]).join('\n'));setTechReason('');}}><option value="">—</option>{config.technicians.map((tech:any)=><option key={tech.id} value={tech.id}>{tech.name}</option>)}</select></Field>
    {currentTech&&<><Field label={el?'Δεξιότητες (μία ανά γραμμή)':'Skills (one per line)'}><textarea data-testid="support-technician-skills" rows={5} value={technicianSkillsText} onChange={e=>setTechnicianSkillsText(e.target.value)} placeholder="diagnostics\nECU calibration"/></Field>{!confirmation.quick&&<Field label={el?'Αιτιολογία αλλαγής':'Change reason'}><input data-testid="support-technician-skills-reason" required minLength={3} value={techReason} onChange={e=>setTechReason(e.target.value)}/></Field>}<Button type="submit" disabled={busy} data-testid="support-save-technician-skills"><Save size={15}/>{el?'Αποθήκευση δεξιοτήτων':'Save skills'}</Button></>}
   </form>
  </div>
  {policy&&<div className="support-routing-editor" role="dialog" aria-modal="true" aria-label={el?'Κανόνας δρομολόγησης':'Routing rule'}>
   <form onSubmit={savePolicy}>
    <div className="support-routing-editor-heading"><h3>{policy.id?(el?'Επεξεργασία κανόνα':'Edit routing rule'):(el?'Νέος κανόνας':'New routing rule')}</h3><button type="button" aria-label={el?'Κλείσιμο':'Close'} onClick={()=>setPolicy(null)}>×</button></div>
    <div className="form-grid"><Field label={el?'Όνομα':'Rule name'}><input data-testid="support-rule-name" required minLength={2} maxLength={120} value={policy.name} onChange={e=>setPolicy({...policy,name:e.target.value})}/></Field><Field label={el?'Κατηγορία':'Category'}><select data-testid="support-rule-category" value={policy.category} onChange={e=>setPolicy({...policy,category:e.target.value})}><option value="technical">{el?'Τεχνική':'Technical'}</option><option value="sales">{el?'Πωλήσεις':'Sales'}</option></select></Field></div>
    <div className="form-grid"><Field label={el?'Μάρκα οχήματος (προαιρετικό)':'Vehicle make (optional)'}><select data-testid="support-rule-make" value={policy.vehicle_make_id||''} onChange={e=>setPolicy({...policy,vehicle_make_id:e.target.value})}><option value="">{el?'Όλες οι μάρκες':'All makes'}</option>{config.vehicle_makes.map((make:any)=><option key={make.id} value={make.id}>{make.name}</option>)}</select></Field><Field label={el?'Προϊόν / εργαλείο (προαιρετικό)':'Product or tool (optional)'}><select data-testid="support-rule-product" value={policy.product_id||''} onChange={e=>setPolicy({...policy,product_id:e.target.value})}><option value="">{el?'Όλα τα προϊόντα':'All products'}</option>{config.products.map((product:any)=><option key={product.id} value={product.id}>{product.title}{product.sku?` · ${product.sku}`:''}</option>)}</select></Field></div>
    <Field label={el?'Απαιτούμενες δεξιότητες (μία ανά γραμμή)':'Required technician skills (one per line)'}><textarea data-testid="support-rule-skills" rows={4} required value={policySkillsText} onChange={e=>setPolicySkillsText(e.target.value)}/></Field>
    <label className="checkbox-label"><input data-testid="support-rule-enabled" type="checkbox" checked={policy.enabled} onChange={e=>setPolicy({...policy,enabled:e.target.checked})}/>{el?'Ενεργός κανόνας':'Rule enabled'}</label>
    <Notice>{el?'Επιλέγεται ο πιο συγκεκριμένος μοναδικός κανόνας. Χωρίς κατάλληλο τεχνικό, το αίτημα μένει στην ουρά.':'The single most specific matching rule wins. Requests stay in the fallback queue when no qualified technician is available.'}</Notice>
    <div className="form-actions"><Button type="button" variant="secondary" onClick={()=>setPolicy(null)}>{t('cancel')}</Button><Button type="submit" disabled={busy} data-testid="support-save-routing-rule"><Check size={15}/>{busy?t('loading'):t('save')}</Button></div>
   </form>
  </div>}
 </section>;
}
