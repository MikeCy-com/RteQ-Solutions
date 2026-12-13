import React,{useState} from 'react';
import {Plus,Search,ArrowUpRight,Archive,ShieldCheck} from 'lucide-react';
import {Button,Badge,Empty} from './Elements';

type Props={services:any[];language:string;canManage:boolean;canApprove?:boolean;portal:boolean;
 onCreate:()=>void;onEdit:(service:any)=>void;onRequest:(service:any)=>void;onDeactivate:(service:any)=>void;onApprove?:(service:any)=>void};

export default function FileServicePriceList({services,language,canManage,canApprove=false,portal,onCreate,onEdit,onRequest,onDeactivate,onApprove}:Props){
 const greek=language==='el';const[search,setSearch]=useState(''),[category,setCategory]=useState('');
 const localized=(v:any)=>typeof v==='string'?v:(v?.[language]||v?.en||v?.el||'');
 const visibleServices=portal?services.filter(service=>service.status==='active'):services;
 const categories=Array.from(new Set(visibleServices.map(service=>service.category||'general'))).sort();
 const rows=visibleServices.filter(s=>(!category||s.category===category)&&
  [localized(s.name),localized(s.description),s.category].join(' ').toLowerCase().includes(search.toLowerCase()))
  .sort((a,b)=>(a.category||'').localeCompare(b.category||'')||localized(a.name).localeCompare(localized(b.name)));
 return <section className="file-service-price-list" data-testid="file-service-price-list">
  <header className="file-section-heading"><div><h2>{greek?'Κατάλογος υπηρεσιών και τιμές':'File services & token prices'}</h2><p>{greek?'Οι τιμές καθορίζονται από τον διαχειριστή. Η τελική χρέωση επιβεβαιώνεται στη διαδικασία παραγγελίας.':'Prices are set by staff. Fitment, available credits and final charges are verified during the order workflow.'}</p></div>
   {canManage&&<Button data-testid="add-file-service" onClick={onCreate}><Plus size={16}/>{greek?'Νέα υπηρεσία':'Add service'}</Button>}</header>
  <div className="file-catalog-toolbar"><label className="file-catalog-search"><Search size={17}/><input aria-label={greek?'Αναζήτηση υπηρεσίας':'Search services'} data-testid="file-service-search" value={search} onChange={e=>setSearch(e.target.value)} placeholder={greek?'Αναζήτηση υπηρεσίας':'Search by service or category'}/></label>
   <select aria-label={greek?'Κατηγορία':'Category'} value={category} onChange={e=>setCategory(e.target.value)}><option value="">{greek?'Όλες οι κατηγορίες':'All categories'}</option>{categories.map(value=><option key={value} value={value}>{value}</option>)}</select>
  </div>
  {rows.length?<div className="table-wrap"><table className="file-price-table">
   <thead><tr><th>{greek?'Υπηρεσία':'Service'}</th><th>{greek?'Κατηγορία':'Category'}</th><th>{greek?'Πιστώσεις':'Credits'}</th>{canManage&&<th>{greek?'Κατάσταση':'Status'}</th>}<th>{greek?'Ενέργειες':'Actions'}</th></tr></thead>
   <tbody>{rows.map(s=><tr key={s.id} data-testid={`service-definition-${s.id}`}><td><strong>{localized(s.name)}</strong><small>{localized(s.description)}</small>{s.turnaround_target_hours&&<small>{greek?'Εκτιμώμενος χρόνος':'Estimated target'}: {s.turnaround_target_hours}h</small>}</td><td>{s.category}</td><td className="file-price-value">{s.token_price} <small>{greek?'πιστώσεις':'credits'}</small></td>{canManage&&<td><Badge value={s.status}/></td>}<td>
   {canManage?<div className="file-row-actions"><Button variant="secondary small" data-testid={`edit-service-${s.id}`} onClick={()=>onEdit(s)}>{greek?'Επεξεργασία':'Edit'}<ArrowUpRight size={14}/></Button>{canApprove&&s.approval_state==='pending_approval'&&<Button variant="secondary small" data-testid={`approve-service-${s.id}`} onClick={()=>onApprove?.(s)}><ShieldCheck size={14}/>{greek?'Έγκριση':'Approve'}</Button>}{s.status!=='inactive'&&<Button variant="secondary small" data-testid={`remove-service-${s.id}`} onClick={()=>onDeactivate(s)}><Archive size={14}/>{greek?'Αφαίρεση':'Remove'}</Button>}</div>:portal&&s.status==='active'?<Button variant="secondary small" data-testid={`request-service-${s.id}`} onClick={()=>onRequest(s)}>{greek?'Επιλογή':'Select'}<ArrowUpRight size={14}/></Button>:null}
   </td></tr>)}</tbody>
  </table></div>:<Empty title={greek?'Δεν βρέθηκαν υπηρεσίες':'No services match your search'}/>}
 </section>;
}
