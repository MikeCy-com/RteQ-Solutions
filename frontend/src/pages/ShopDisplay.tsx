import React,{useState} from 'react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,Field,PageHeading} from '../components/Elements';
import {Pager,useCatalogue} from './PersonalShop';

export default function ShopDisplay({embedded=false}:{embedded?:boolean}={}){
 const {user,language,error,local}=useApp(),L=(a:string,b:string)=>language==='el'?b:a;
 const [settings,setSettings]=useState<any>(),[names,setNames]=useState<Record<string,string>>({});
 const [busy,setBusy]=useState(false),[reload,retry]=useState(0),[failed,fail]=useState(false);
 const allowed=user.permissions.includes('marketing.write')||(user.roles.some((r:string)=>['admin','super_admin'].includes(r))&&user.permissions.includes('cms.write'));
 const c=useCatalogue(allowed);
 useResourceEffect(()=>{
  if(!allowed)return;
  let live=true;fail(false);
  api('/shop/portal/display').then(row=>{
   if(!live)return;setSettings(row);setNames(Object.fromEntries(row.selected.map((r:any)=>[r.id,local(r.publication.title)])));
  }).catch(()=>{if(live)fail(true);});
  return()=>{live=false;};
 },[allowed,reload]);
 if(!allowed)return <p>{L('Marketing access required','Απαιτείται πρόσβαση μάρκετινγκ')}</p>;
 if(failed)return <Button onClick={()=>retry(x=>x+1)}>{L('Retry','Επανάληψη')}</Button>;
 if(!settings)return <p role="status">{L('Loading…','Φόρτωση…')}</p>;
 const {mode,products,revision}=settings;
 const edit=(ids:string[])=>setSettings({...settings,products:ids});
 const save=async()=>{
  if(busy)return;setBusy(true);
  try{
   const result=await api('/shop/portal/display','PUT',{mode,products,revision});
   setSettings({...settings,revision:result.revision});toast.success(L('Overview updated','Η επισκόπηση ενημερώθηκε'));
  }catch(err){error(err);}finally{setBusy(false);}
 };
 return <>
  {!embedded&&<PageHeading title={L('Customer shop','Κατάστημα πελάτη')} subtitle={L('Choose what appears on customer Overview. Saving updates all customer accounts.','Επιλέξτε προϊόντα για την επισκόπηση όλων των πελατών.')}/>}
  <section className="rq-panel">
   <Field label={L('Display mode','Τρόπος προβολής')}><select disabled={busy} value={mode} onChange={e=>setSettings({...settings,mode:e.target.value})}>
    <option value="combined">{L('Team selections and automatic suggestions','Επιλογές ομάδας και αυτόματες προτάσεις')}</option>
    <option value="automatic">{L('Automatic suggestions only','Μόνο αυτόματες προτάσεις')}</option>
    <option value="manual">{L('Team selections only','Μόνο επιλογές ομάδας')}</option>
    <option value="off">{L('Hide suggestions','Απόκρυψη προτάσεων')}</option>
   </select></Field>
   <p>{L('Choose up to six published items. Automatic suggestions use permitted device matches, favourites and cart categories.','Επιλέξτε έως έξι δημοσιευμένα προϊόντα. Οι προτάσεις αξιοποιούν συσκευές, αγαπημένα και καλάθι.')}</p>
   <div className="rq-actions">{products.map((id:string)=><button className="btn secondary small" disabled={busy} key={id} onClick={()=>edit(products.filter((v:string)=>v!==id))}>{names[id]||L('Unavailable','Μη διαθέσιμο')} ×</button>)}</div>
   <input type="search" maxLength={80} aria-label={L('Find products','Εύρεση προϊόντων')} value={c.query} onChange={e=>c.change(e.target.value)} placeholder={L('Product name, brand or SKU','Προϊόν, μάρκα ή SKU')}/>
   {c.failed?<Button onClick={c.refresh}>{L('Retry','Επανάληψη')}</Button>:<div className="rq-picker">{c.list?.products?.map((row:any)=><label className="rq-choice" key={row.id}>
    <input type="checkbox" checked={products.includes(row.id)} disabled={busy||(products.length>=6&&!products.includes(row.id))} onChange={e=>{
     setNames({...names,[row.id]:local(row.title)});edit(e.target.checked?[...products,row.id]:products.filter((v:string)=>v!==row.id));
    }}/>{local(row.title)} · {row.sku}
   </label>)}</div>}
   <Pager catalogue={c}/>
   <Button disabled={busy||(mode==='manual'&&!products.length)} onClick={save}>{L('Save to Overview','Αποθήκευση στην επισκόπηση')}</Button>
  </section>
 </>;
}
