import React,{useState} from 'react';
import {Plus,Pencil,Archive} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {Button,Modal,Field,Badge,Empty} from './Elements';

const blank=()=>({code:'',name:{en:'',el:''},status:'active',sort_order:0});
type Props={methods:any[];greek:boolean;canManage:boolean;onChanged:()=>void;onError:(error:any)=>void};

export default function FileReadMethodManager({methods,greek,canManage,onChanged,onError}:Props){
 const[editing,setEditing]=useState<any|null>(null),[busy,setBusy]=useState(false);
 const save=async(e:React.FormEvent)=>{e.preventDefault();if(!editing)return;setBusy(true);
  try{
   await api('/file-read-methods'+(editing.id?'/'+editing.id:''),editing.id?'PUT':'POST',{
    code:editing.code,name:editing.name,status:editing.status,sort_order:Number(editing.sort_order)||0
   });
   toast.success(greek?'Αποθηκεύτηκε':'Saved');setEditing(null);onChanged();
  }catch(error){onError(error);}finally{setBusy(false);}
 };
 const disable=async(method:any)=>{if(!window.confirm(greek?'Απενεργοποίηση μεθόδου; Οι παλιές παραγγελίες θα διατηρηθούν.':'Deactivate this method? Existing orders will be retained.'))return;
  setBusy(true);
  try{await api('/file-read-methods/'+method.id,'PUT',{code:method.code,name:method.name,status:'inactive',sort_order:method.sort_order||0});onChanged();}
  catch(error){onError(error);}finally{setBusy(false);}
 };
 return <section className="file-method-manager" data-testid="file-read-methods">
  <header className="file-section-heading"><div><h2>{greek?'Μέθοδοι ανάγνωσης':'Read methods'}</h2><p>{greek?'Οι ενεργές μέθοδοι εμφανίζονται στις νέες παραγγελίες. Η απενεργοποίηση δεν διαγράφει ιστορικά στοιχεία.':'Active methods appear in new orders. Deactivation preserves historical order records.'}</p></div>
   {canManage&&<Button data-testid="add-file-read-method" onClick={()=>setEditing(blank())}><Plus size={16}/>{greek?'Προσθήκη μεθόδου':'Add read method'}</Button>}</header>
  {methods.length?<div className="table-wrap"><table className="file-price-table"><thead><tr><th>{greek?'Κωδικός':'Code'}</th><th>{greek?'Όνομα':'Name'}</th><th>{greek?'Κατάσταση':'Status'}</th><th>{greek?'Ενέργειες':'Actions'}</th></tr></thead><tbody>
  {methods.map(method=><tr key={method.id} data-testid={`file-method-${method.code}`}><td className="mono">{method.code}</td><td>{method.name?.[greek?'el':'en']||method.name?.en}</td><td><Badge value={method.status}/></td><td><div className="file-row-actions">
   {canManage&&<Button variant="secondary small" onClick={()=>setEditing(method)}><Pencil size={14}/>{greek?'Επεξεργασία':'Edit'}</Button>}
   {canManage&&method.status==='active'&&<Button disabled={busy} variant="secondary small" onClick={()=>disable(method)}><Archive size={14}/>{greek?'Αφαίρεση':'Remove'}</Button>}
  </div></td></tr>)}</tbody></table></div>:<Empty title={greek?'Δεν υπάρχουν μέθοδοι ανάγνωσης':'No read methods configured'}/>}
  {editing&&<Modal open onClose={()=>!busy&&setEditing(null)} title={editing.id?(greek?'Επεξεργασία μεθόδου':'Edit read method'):(greek?'Νέα μέθοδος':'New read method')}>
   <form onSubmit={save}><div className="form-grid">
    <Field label={greek?'Σταθερός κωδικός':'Permanent code'}><input data-testid="read-method-code" required minLength={2} maxLength={48} pattern="[a-z][a-z0-9_-]*" disabled={!!editing.id} value={editing.code} onChange={e=>setEditing({...editing,code:e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g,'')})}/></Field>
    {(['en','el'] as const).map(lang=><Field key={lang} label={`Name · ${lang.toUpperCase()}`}><input required maxLength={100} value={editing.name?.[lang]||''} onChange={e=>setEditing({...editing,name:{...editing.name,[lang]:e.target.value}})}/></Field>)}
    <Field label={greek?'Σειρά εμφάνισης':'Display order'}><input type="number" min={0} max={10000} value={editing.sort_order||0} onChange={e=>setEditing({...editing,sort_order:Number(e.target.value)})}/></Field>
    <Field label={greek?'Κατάσταση':'Status'}><select value={editing.status} onChange={e=>setEditing({...editing,status:e.target.value})}><option value="active">{greek?'Ενεργή':'Active'}</option><option value="inactive">{greek?'Ανενεργή':'Inactive'}</option></select></Field>
   </div><div className="file-modal-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setEditing(null)}>{greek?'Άκυρο':'Cancel'}</Button><Button type="submit" disabled={busy}>{greek?'Αποθήκευση':'Save'}</Button></div></form>
  </Modal>}
 </section>;
}
