import React,{useState} from 'react';
import {api} from '../../api';
import {Link} from 'react-router-dom';
import {useApp} from '../../context';
import './licence-targets.css';

export function eligibleTools(rows:any[], definitions:any[]|undefined, ids:string[]){
 const selected=ids.map(id=>definitions?.find(d=>d.id===id));
 if(!ids.length||selected.some(d=>!d||d.status!=='active'))return null;
 const required=selected.filter(d=>d.requires_tool);
 return rows.filter(tool=>required.every(d=>d.eligible_product_ids?.includes(tool.id)));
}

export default function LicenceTargets({product,tools:initialTools,definitions,onChange,canManage,nextAfter,excludeId}:{
 product:any;tools:any[];nextAfter?:string;excludeId?:string;definitions?:any[];onChange:(ids:string[])=>void;canManage:boolean;
}){
 const {language,local}=useApp();
 const [query,filter]=useState('');
 const t=(en:string,el:string)=>language==='el'?el:en;
 const [extra,setExtra]=useState<any[]>([]);
 const [loading,setLoading]=useState(false),[failed,setFailed]=useState(false);
 const [cursor,setCursor]=useState<string|null>(null);
 const after=cursor===null?nextAfter:cursor;
 const tools=[...initialTools,...extra];
 const loadMore=async()=>{
  if(loading||!after)return;
  setLoading(true);setFailed(false);
  try{
   const page:any[]=await api('/shop/products/select?after='+encodeURIComponent(after));
   setExtra(old=>[...old,...page.filter(tool=>tool.id!==excludeId)]);
   setCursor(page.length===500?page[499].id:'');
  }catch{setFailed(true);}finally{setLoading(false);}
 };
 const ids:string[]=product.eligible_tool_ids||[];
 const allowed=eligibleTools(tools,definitions,product.license_definition_ids||[]);
 const label=(tool:any)=>[local(tool.title),tool.sku].filter(Boolean).join(' · ');
 const available=allowed?.filter(tool=>label(tool).toLowerCase().includes(query.trim().toLowerCase()))||[];
 const missing=ids.filter(id=>!allowed?.some(tool=>tool.id===id));
 const remove=(id:string)=>onChange(ids.filter(value=>value!==id));
 return <div className="licence-target-picker" data-testid="shop-product-eligible-tool-ids" tabIndex={-1}>
  {canManage&&<Link className="text-link" target="_blank" rel="noreferrer" to="/workspace/shop/licenses?tab=definitions">
   {t('Manage licence definitions','Διαχείριση ορισμών αδειών')} ↗
  </Link>}
  {allowed===null?<p role="status">{t('Select an active licence definition first. Existing choices are kept until you remove them.','Επιλέξτε ενεργό ορισμό άδειας. Οι υπάρχουσες επιλογές διατηρούνται μέχρι να τις αφαιρέσετε.')}</p>:
   !allowed.length&&!after?<p role="alert">{t('No available tool matches every selected definition. Check the eligible products in each definition.','Κανένα διαθέσιμο εργαλείο δεν αντιστοιχεί σε όλους τους ορισμούς. Ελέγξτε τα συμβατά προϊόντα κάθε ορισμού.')}</p>:
   <label>{t('Find a compatible tool by name or SKU','Αναζήτηση συμβατού εργαλείου με όνομα ή SKU')}
    <input type="search" value={query} onChange={event=>filter(event.target.value)} onKeyDown={event=>{if(event.key==='Enter')event.preventDefault();}}/>
   </label>}
  {allowed&&after&&<div>
   <p role="status">{failed?t('Could not load tools. Please retry.','Αδυναμία φόρτωσης. Δοκιμάστε ξανά.'):t('Search covers loaded tools. More products are available.','Η αναζήτηση καλύπτει τα φορτωμένα εργαλεία. Υπάρχουν και άλλα προϊόντα.')}</p>
   <button type="button" className="btn small secondary" data-testid="more-licence-tools" disabled={loading} onClick={loadMore}>{t('Load more tools','Περισσότερα εργαλεία')}</button>
  </div>}
  <small role="status">{t('Selected','Επιλεγμένα')} · {ids.length} / 100</small>
  {missing.map(id=><div key={id} className="licence-target-warning">
   <span>{tools.some(tool=>tool.id===id)?label(tools.find(tool=>tool.id===id)):id} · {after&&!tools.some(tool=>tool.id===id)?t('Not loaded yet','Δεν έχει φορτωθεί ακόμη'):t('Check compatibility','Έλεγχος συμβατότητας')}</span>
   <button type="button" className="btn small secondary" onClick={()=>remove(id)}>{t('Remove','Αφαίρεση')}</button>
  </div>)}
  {!!allowed?.length&&<div className="licence-target-list">
   {available.map(tool=><label key={tool.id}>
    <input type="checkbox" checked={ids.includes(tool.id)} disabled={!ids.includes(tool.id)&&ids.length>=100}
     onChange={event=>event.target.checked?onChange([...ids,tool.id]):remove(tool.id)}/>
    <span>{label(tool)}</span>
   </label>)}
   {!available.length&&<p>{t('No matching tools','Δεν βρέθηκαν εργαλεία')}</p>}
  </div>}
 </div>;
}
