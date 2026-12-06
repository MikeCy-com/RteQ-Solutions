import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice} from './Elements';

export default function PosCustomerSelect({cart,disabled,onSelect}:{cart:any;disabled:boolean;onSelect:(customerId:string|null)=>Promise<void>}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [query,setQuery]=useState(''),[results,setResults]=useState<any[]>([]),[busy,setBusy]=useState(false),[searched,setSearched]=useState(false);
 const search=async(e:React.FormEvent)=>{e.preventDefault();if(busy||query.trim().length<2)return;setBusy(true);try{setResults(await api('/pos/customers/search?q='+encodeURIComponent(query.trim())));setSearched(true);}catch(e){error(e);}finally{setBusy(false);}};
 const select=async(id:string|null)=>{setBusy(true);try{await onSelect(id);setResults([]);setQuery('');setSearched(false);}catch(e){error(e);}finally{setBusy(false);}};
 return <section className="pos-customer-select" data-testid="pos-customer-select">
 <h3>{t('Customer','Πελάτης')}</h3>
 {cart?.customer_id?<><strong>{cart.customer_snapshot?.name||cart.customer_id}</strong><p>{t('Approved account pricing is applied to this cart.','Οι εγκεκριμένες τιμές του πελάτη εφαρμόζονται στο καλάθι.')}</p><Button variant="secondary small" disabled={busy||disabled} onClick={()=>void select(null)}>{t('Use anonymous retail sale','Ανώνυμη λιανική πώληση')}</Button></>:<p>{t('Anonymous retail sale','Ανώνυμη λιανική πώληση')}</p>}
 <form onSubmit={search}><Field label={t('Find existing CRM customer','Αναζήτηση υπάρχοντος πελάτη')}><input disabled={busy||disabled} minLength={2} maxLength={100} value={query} onChange={e=>{setQuery(e.target.value);setResults([]);setSearched(false);}}/></Field><Button disabled={busy||disabled||query.trim().length<2}>{t('Search','Αναζήτηση')}</Button></form>
 {searched&&!results.length&&<p>{t('No eligible customers in your CRM scope.','Δεν βρέθηκαν διαθέσιμοι πελάτες.')}</p>}
 {results.map(row=><div key={row.id}><strong>{row.name}</strong><small> · {row.customer_type||'—'} · {row.country_code||'—'}</small><Button variant="secondary small" disabled={busy||disabled} onClick={()=>void select(row.id)}>{t('Select and reprice','Επιλογή και ανατιμολόγηση')}</Button></div>)}
 {cart?.customer_id&&<Notice>{t('Registered customer payment requires an approved receipt and invoicing policy.','Η πληρωμή εγγεγραμμένου πελάτη απαιτεί εγκεκριμένη πολιτική παραστατικών.')}</Notice>}
 </section>;
}
