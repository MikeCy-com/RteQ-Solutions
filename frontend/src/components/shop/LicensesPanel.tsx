import React,{useRef,useState} from 'react';
import {ArrowUpRight,Search} from 'lucide-react';
import {Link} from 'react-router-dom';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Badge,Button,DateText} from '../Elements';
import {DirectoriesPanel} from './DirectoriesPanel';

const PAGE_SIZE=50;
const licenseKinds=['all','updates','support-licenses','subscriptions'];

export const LicensesPanel=()=>{
 const{language,error,user}=useApp();
 const initialSearch=(new URLSearchParams(window.location.search).get('q')||'').slice(0,100);
 const[tab,setTab]=useState(()=>new URLSearchParams(window.location.search).get('tab')==='definitions'?'definitions':'records'),[kind,setKind]=useState('all'),[status,setStatus]=useState(''),[search,setSearch]=useState(initialSearch),[appliedSearch,setAppliedSearch]=useState(initialSearch),[data,setData]=useState<any>(null),[busy,setBusy]=useState(false);
 const english=language!=='el';
 const generation=useRef(0);
 const [failed,setFailed]=useState(false);
 const load=async(skip=0,append=false)=>{
  const id=++generation.current;
  setBusy(true);setFailed(false);
  if(!append)setData(null);
  try{
   const query=new URLSearchParams({kind,status,q:appliedSearch,skip:String(skip),limit:String(PAGE_SIZE)});
   const result=await api(`/shop/management/licenses?${query}`);
   if(id!==generation.current)return;
   setData((current:any)=>append&&current?{...result,items:[...current.items,...result.items]}:result);
  }catch(e){if(id===generation.current){setFailed(true);error(e);}}finally{if(id===generation.current)setBusy(false);}
 };
 useResourceEffect(()=>{if(tab==='records')load(0);return()=>{generation.current+=1;};},[tab,kind,status,appliedSearch]);
 const names:any={all:english?'All license types':'Όλοι οι τύποι',updates:english?'Update licenses':'Άδειες ενημερώσεων','support-licenses':english?'Support licenses':'Άδειες υποστήριξης',subscriptions:english?'Subscriptions':'Συνδρομές'};
 const statusName:any={...Object.fromEntries([7,30,60,90].map(days=>['expiring_'+days,english?'Expires within '+days+' days':'Λήγει εντός '+days+' ημερών'])),active:english?'Active':'Ενεργή',scheduled:english?'Scheduled':'Προγραμματισμένη',expired:english?'Expired':'Ληγμένη',suspended:english?'Suspended':'Σε αναστολή',cancelled:english?'Cancelled':'Ακυρωμένη'};
 return <section data-testid="shop-license-workspace">
  <div className="c360-subnav" aria-label={english?'License sections':'Ενότητες αδειών'}>
   <button type="button" className={tab==='records'?'active':''} data-testid="shop-license-tab-records" onClick={()=>setTab('records')}>{english?'Customer licenses':'Άδειες πελατών'}</button>
   <button type="button" className={tab==='definitions'?'active':''} data-testid="shop-license-tab-definitions" onClick={()=>setTab('definitions')}>{english?'License definitions':'Ορισμοί αδειών'}</button>
  </div>
  {tab==='definitions'?<DirectoriesPanel kind="license-definitions"/>:<>
   <div className="c360-section-top"><div><h2>{english?'Customer licenses & subscriptions':'Άδειες & συνδρομές πελατών'}</h2><p className="c360-muted">{english?'These are the existing Customer 360 records. Open a customer to assign, renew, suspend or cancel a license in its authoritative profile.':'Αυτές είναι οι υπάρχουσες εγγραφές του Customer 360. Ανοίξτε τον πελάτη για ανάθεση, ανανέωση, αναστολή ή ακύρωση άδειας στο κύριο προφίλ του.'}</p></div>{user.permissions.includes('customer.read')&&<Link className="btn secondary" data-testid="shop-license-customer-list" to="/workspace/customers">{english?'Find a customer':'Εύρεση πελάτη'}<ArrowUpRight size={14}/></Link>}</div>
   <form className="shop-license-filters" onSubmit={e=>{e.preventDefault();setAppliedSearch(search.trim());}}>
    <label><span>{english?'Type':'Τύπος'}</span><select data-testid="shop-license-filter-kind" value={kind} onChange={e=>setKind(e.target.value)}>{licenseKinds.map(value=><option key={value} value={value}>{names[value]}</option>)}</select></label>
    <label><span>{english?'Status':'Κατάσταση'}</span><select data-testid="shop-license-filter-status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">{english?'All statuses':'Όλες οι καταστάσεις'}</option>{Object.entries(statusName).map(([value,label])=><option key={value} value={value}>{label as string}</option>)}</select></label>
    <label className="shop-license-search"><span>{english?'Customer, license or purchase reference':'Πελάτης, άδεια ή αναφορά αγοράς'}</span><div><input data-testid="shop-license-search" value={search} onChange={e=>setSearch(e.target.value)} placeholder={english?'Search records':'Αναζήτηση εγγραφών'}/><Button type="submit" variant="secondary"><Search size={15}/>{english?'Search':'Αναζήτηση'}</Button></div></label>
   </form>
   {failed&&<div role="alert">{english?'Could not load licences.':'Αδυναμία φόρτωσης αδειών.'} <Button variant="secondary small" onClick={()=>load()}>{english?'Retry':'Επανάληψη'}</Button></div>}
   {data&&<p role="status">{english?'Matching licences':'Άδειες'} · {data.total}{status.startsWith('expiring_')&&(english?' · Earliest expiry first':' · Πρώτα οι πλησιέστερες λήξεις')}</p>}
   {data?.items?.length?<>
    <div className="shop-license-list" data-testid="shop-license-record-list">{data.items.map((row:any)=><article className="shop-license-record" key={`${row.kind}:${row.id}`} data-testid={`shop-license-record-${row.id}`}>
     <div className="shop-license-record-main"><div><strong>{row.name}</strong><small>{names[row.kind]||row.kind}{row.license_type?` · ${row.license_type}`:''}{row.purchase_reference?` · ${english?'Purchase':'Αγορά'} ${row.purchase_reference}`:''}</small></div><Badge value={row.effective_status||row.status}/></div>
     <div className="shop-license-record-meta"><span><small>{english?'Customer':'Πελάτης'}</small><strong>{row.customer_name}</strong></span><span><small>{english?'Valid from':'Ισχύει από'}</small><DateText value={row.starts_at}/></span><span><small>{english?'Valid until':'Ισχύει έως'}</small><DateText value={row.ends_at}/></span>{row.tool_id&&<span><small>{english?'Tool':'Εργαλείο'}</small><strong>{row.tool_name||row.tool_id}</strong></span>}</div>
     {user.permissions.includes('customer.read')&&<footer><Link data-testid={`shop-license-open-customer-${row.id}`} className="btn secondary small" to={`/workspace/customers/${encodeURIComponent(row.customer_id)}?section=licenses&license=${encodeURIComponent(row.kind)}${row.tool_id?'&tool='+encodeURIComponent(row.tool_id):''}`}>{english?'Manage in Customer 360':'Διαχείριση στο Customer 360'}<ArrowUpRight size={13}/></Link></footer>}
    </article>)}</div>
    {data.has_more&&<div className="shop-license-more"><Button variant="secondary" data-testid="shop-license-load-more" disabled={busy} onClick={()=>load(data.items.length,true)}>{busy?(english?'Loading…':'Φόρτωση…'):(english?'Load more licenses':'Περισσότερες άδειες')}</Button></div>}
   </>:!failed&&<p className="c360-empty" data-testid="shop-license-empty">{data?(english?'No customer licenses match these filters.':'Δεν υπάρχουν άδειες πελατών για αυτά τα φίλτρα.'):(english?'Loading licenses…':'Φόρτωση αδειών…')}</p>}
   <p className="c360-gate" data-testid="shop-license-fulfilment-gate">{english?'Manual assignment uses the existing Customer 360 license records. Provider activation is not claimed here; automatic paid-order fulfillment and vendor activation remain gated until verified adapters and approvals exist.':'Η χειροκίνητη ανάθεση χρησιμοποιεί τις υπάρχουσες εγγραφές αδειών του Customer 360. Δεν δηλώνεται ενεργοποίηση από πάροχο εδώ· η αυτόματη εκτέλεση πληρωμένων παραγγελιών και η ενεργοποίηση προμηθευτή παραμένουν κλειδωμένες μέχρι να υπάρχουν επαληθευμένοι προσαρμογείς και εγκρίσεις.'}</p>
  </>}
 </section>;
};
