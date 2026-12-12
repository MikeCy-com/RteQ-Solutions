import React,{useEffect,useRef,useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {Search} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {Modal} from './Elements';
import './admin-search.css';

type Result={title:string;detail:string;path:string};
type Group={label:string;results:Result[];failed?:boolean};

export function searchSources(permissions:string[],el:boolean){
 const has=(p:string)=>permissions.includes(p);
 const groups:{label:string;path:(q:string)=>string;map:(r:any)=>Result}[]=[];
 if(has('customer.read'))groups.push({
  label:el?'Πελάτες και σχετικά στοιχεία':'Customers and related records',
  path:q=>'/crm/customers?include_summary=false&limit=6&search='+q,
  map:r=>{
   const base='/workspace/customers/'+encodeURIComponent(r.id);
   const matches:string[]=r.matched_by||[];
   const ticket=has('support.read')&&r.matched_targets?.find((m:any)=>m.kind==='ticket_number');
   const invoice=has('finance.read')&&matches.includes('invoice_number');
   const tool=has('tools.read')&&matches.some(k=>k==='tool_serial'||k==='device_serial');
   return {title:r.business_name||r.name||r.full_name||r.id,
    detail:ticket?(el?'Αίτημα υποστήριξης':'Support ticket'):invoice?(el?'Τιμολόγια':'Invoices'):tool?(el?'Συσκευές':'Devices'):(el?'Πελάτης':'Customer'),
    path:ticket?'/workspace/support/'+encodeURIComponent(ticket.id):base+(invoice?'?section=accounting':tool?'?section=tools':'')};
  }
 });
 if(has('shop.products.view'))groups.push({
  label:el?'Προϊόντα':'Products',path:q=>'/shop/products?page_size=6&q='+q,
  map:r=>({title:r.title?.[el?'el':'en']||r.title?.en||r.title?.el||r.sku,detail:[r.sku,r.status].filter(Boolean).join(' · '),
   path:'/workspace/shop/products?q='+encodeURIComponent(r.sku||r.title?.en||r.title?.el||'')})
 });
 if(has('shop.licenses.view')&&has('licenses.read'))groups.push({
  label:el?'Άδειες':'Licences',path:q=>'/shop/management/licenses?limit=6&q='+q,
  map:r=>({title:r.name||r.license_type,detail:[r.customer_name,r.tool_name,r.effective_status].filter(Boolean).join(' · '),
   path:has('customer.read')?'/workspace/customers/'+encodeURIComponent(r.customer_id)+'?section=licenses&license='+encodeURIComponent(r.kind)+(r.tool_id?'&tool='+encodeURIComponent(r.tool_id):''):
    '/workspace/shop/licenses?q='+encodeURIComponent(r.id)})
 });
 return groups;
}

export default function AdminSearch(){
 const {user,language}=useApp();
 const location=useLocation();
 const [open,setOpen]=useState(false),[term,setTerm]=useState(''),[results,setResults]=useState<Group[]|null>(null);
 const [busy,setBusy]=useState(false);
 const generation=useRef({version:0}).current;
 const permissionKey=(user.permissions||[]).join('|');
 const el=language==='el';
 const groups=searchSources(user.permissions||[],el);
 const enabled=user.roles.includes('super_admin')&&groups.length>0;
 const close=React.useCallback(()=>{generation.version++;setTerm('');setResults(null);setBusy(false);setOpen(false);},[generation]);
 useEffect(()=>{
  close();
  if(!enabled)return;
  const shortcut=(event:KeyboardEvent)=>{
   if(event.defaultPrevented||event.repeat||!(event.ctrlKey||event.metaKey)||event.key.toLowerCase()!=='k')return;
   if(document.querySelector('[role="dialog"]')||(event.target as HTMLElement)?.closest?.('input,textarea,select,[contenteditable=true]'))return;
   event.preventDefault();setOpen(true);
  };
  window.addEventListener('keydown',shortcut);
  return()=>{generation.version++;window.removeEventListener('keydown',shortcut);};
 },[location.key,user.id,enabled,language,permissionKey,close,generation]);
 if(!enabled)return null;
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();
  if(busy||term.trim().length<3)return;
  const version=++generation.version;
  const q=encodeURIComponent(term.trim());
  setBusy(true);setResults(null);
  const next=await Promise.all(groups.map(async group=>{
   try{
    const {items}=await api<{items:any[]}>(group.path(q));
    return {label:group.label,results:items.slice(0,6).map(group.map)};
   }catch{return {label:group.label,results:[],failed:true};}
  }));
  if(version===generation.version){setResults(next);setBusy(false);}
 };
 const label=el?'Αναζήτηση':'Search';
 return <>
  <button type="button" className="rteq-global-search" data-testid="admin-search-open" aria-label={label} title={label+' (Ctrl / ⌘ K)'} onClick={()=>setOpen(true)}>
   <Search size={18} aria-hidden="true"/>
  </button>
  {open&&<Modal open onClose={close} title={el?'Αναζήτηση διαχείρισης':'Search workspace'} description={el?'Τουλάχιστον 3 χαρακτήρες. Έως 6 αποτελέσματα ανά ενότητα.':'Enter at least 3 characters. Up to 6 results per section.'}>
   <form onSubmit={submit} className="rteq-search-form">
    <input autoFocus type="search" autoComplete="off" maxLength={100} aria-label={label} data-testid="admin-search-term"
     placeholder={el?'Όνομα, SKU, αριθμός σειράς, άδεια, τιμολόγιο ή αίτημα':'Name, SKU, serial, licence, invoice or ticket'}
     value={term} onChange={event=>{generation.version++;setBusy(false);setTerm(event.target.value);setResults(null);}}/>
    <button className="btn" type="submit" disabled={busy||term.trim().length<3}>{label}</button>
   </form>
   {busy&&<p role="status">{el?'Αναζήτηση…':'Searching…'}</p>}
   <div className="rteq-search-results" aria-live="polite">
    {results?.map(group=><section key={group.label}>
     <h3>{group.label}</h3>
     {group.failed?<p role="alert">{el?'Μη διαθέσιμο. Δοκιμάστε ξανά.':'Unavailable. Try again.'}</p>:
      !group.results.length?<p>{el?'Δεν βρέθηκαν αποτελέσματα.':'No matches.'}</p>:
      group.results.map((r,i)=><Link key={i} to={r.path} onClick={close}><strong>{r.title}</strong><small>{r.detail}</small></Link>)}
    </section>)}
   </div>
  </Modal>}
 </>;
}
