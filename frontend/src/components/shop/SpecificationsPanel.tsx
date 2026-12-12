import {useEditConfirmation} from '../EditConfirmation';
import React,{useState} from 'react';
import {Plus,Pencil,Trash2} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,Field,Modal,FormActions,Badge} from '../Elements';
import {InlineError} from '../InlineError';

const empty=()=>({code:'',title:{en:'',el:''},description:{en:'',el:''},values:[] as any[],status:'active',order:0,revision:1});
export default function SpecificationsPanel(){
 const confirmation=useEditConfirmation();
 const {language,local,user,error}=useApp();
 const txt=(en:string,el:string)=>language==='el'?el:en;
 const [rows,setRows]=useState<any[]>([]),[editing,setEditing]=useState<any>(false);
 const [form,setForm]=useState<any>(empty()),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null);
 const refresh=()=>api('/shop/specifications').then(setRows).catch(error);
 useResourceEffect(()=>{refresh();},[]);
 const begin=(row?:any)=>{setEditing(row||null);setForm(row?{...row,values:(row.values||[]).map((v:any)=>({...v,title:{...v.title}}))}:empty());setFailure(null);};
 const set=(key:string,v:any)=>setForm((prev:any)=>({...prev,[key]:v}));
 const save=async(e:React.FormEvent)=>{e.preventDefault();if(busy||!await confirmation.ask('save',local(form.title)||form.code,editing?.revision))return;setBusy(true);setFailure(null);try{
  await api('/shop/specifications'+(editing?'/'+editing.id:''),editing?'PUT':'POST',
   {code:form.code,title:form.title,description:form.description,values:form.values,status:form.status,order:Number(form.order),revision:form.revision});
  await refresh();setEditing(false);toast.success(txt('Specification saved','Η προδιαγραφή αποθηκεύτηκε'));
 }catch(e){setFailure(e);}finally{setBusy(false);}};
 return <section data-testid="shop-specifications-panel">
  <div className="c360-section-top"><div><h2>{txt('Specification library','Βιβλιοθήκη προδιαγραφών')}</h2><p>{txt('Reusable names and optional bilingual preset values for any product.','Επαναχρησιμοποιούμενα ονόματα και προεπιλεγμένες δίγλωσσες τιμές για προϊόντα.')}</p></div>
   {user.permissions.includes('shop.products.edit')&&<Button data-testid="shop-specification-add" onClick={()=>begin()}><Plus size={16}/>{txt('Add specification','Νέα προδιαγραφή')}</Button>}</div>
  <div className="c360-record-list">{rows.map(row=><article className="c360-record" key={row.id}><strong>{local(row.title)}</strong><p>{row.code} · {(row.values||[]).length} {txt('preset values','προεπιλεγμένες τιμές')}</p><Badge value={row.status}/>{(row.values||[]).length>0&&<small>{row.values.map((v:any)=>local(v.title)).join(' · ')}</small>}
  {user.permissions.includes('shop.products.edit')&&<footer><Button variant="secondary small" data-testid={`shop-specification-edit-${row.id}`} onClick={()=>begin(row)}><Pencil size={14}/>{txt('Edit','Επεξεργασία')}</Button></footer>}</article>)}</div>
  {!rows.length&&<p className="c360-empty">{txt('No saved specifications yet. Add one to reuse it across products.','Δεν υπάρχουν αποθηκευμένες προδιαγραφές. Προσθέστε μία για χρήση σε πολλά προϊόντα.')}</p>}
  {editing!==false&&<Modal open onClose={()=>setEditing(false)} title={editing?txt('Edit specification','Επεξεργασία προδιαγραφής'):txt('Add specification','Νέα προδιαγραφή')}>
   <form onSubmit={save} data-testid="shop-specification-form"><InlineError error={failure} id="shop-specification-error"/>
    <div className="form-grid"><Field label={txt('Code','Κωδικός')}><input required pattern="[a-z][a-z0-9_-]+" value={form.code} onChange={e=>set('code',e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g,''))} placeholder="operating_voltage"/></Field><Field label={txt('Status','Κατάσταση')}><select value={form.status} onChange={e=>set('status',e.target.value)}><option value="active">{txt('Active','Ενεργή')}</option><option value="archived">{txt('Archived','Αρχειοθετημένη')}</option></select></Field>
    <Field label={txt('Name in English','Όνομα στα Αγγλικά')}><input required maxLength={200} value={form.title.en} onChange={e=>set('title',{...form.title,en:e.target.value})}/></Field><Field label={txt('Name in Greek','Όνομα στα Ελληνικά')}><input required maxLength={200} value={form.title.el} onChange={e=>set('title',{...form.title,el:e.target.value})}/></Field></div>
    <h3>{txt('Preset values (optional)','Προεπιλεγμένες τιμές (προαιρετικά)')}</h3>
    {(form.values||[]).map((v:any,i:number)=><div className="shop-spec-library-row" key={v.id||i}>
     <Field label={txt('English value','Αγγλική τιμή')}><input required maxLength={500} value={v.title.en} onChange={e=>set('values',form.values.map((x:any,j:number)=>j===i?{...x,title:{...x.title,en:e.target.value}}:x))}/></Field>
     <Field label={txt('Greek value','Ελληνική τιμή')}><input required maxLength={500} value={v.title.el} onChange={e=>set('values',form.values.map((x:any,j:number)=>j===i?{...x,title:{...x.title,el:e.target.value}}:x))}/></Field>
     <button type="button" aria-label={txt('Remove preset','Αφαίρεση τιμής')} onClick={()=>set('values',form.values.filter((_:any,j:number)=>i!==j))}><Trash2 size={16}/></button>
    </div>)}
    <Button type="button" variant="secondary small" disabled={form.values.length>=60} onClick={()=>set('values',[...form.values,{id:null,title:{en:'',el:''}}])}><Plus size={15}/>{txt('Add preset value','Προσθήκη τιμής')}</Button>
    <FormActions busy={busy} onClose={()=>setEditing(false)}/>
   </form>{confirmation.dialog}</Modal>}
 </section>;
}
