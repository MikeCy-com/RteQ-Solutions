import Garage,{Renewals} from '../components/Garage';
import React,{useRef,useState} from 'react';
import {useResourceEffect} from '../hooks';
import {Link,Navigate,useLocation} from 'react-router-dom';
import {ArrowUpRight,Plus} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {PageHeading,Button,SearchInput,Badge,Empty} from '../components/Elements';
import {CustomerForm} from '../components/CustomerOnboarding';
import {RecordsPanel} from '../components/customer360/RecordsPanel';
import {RecordForm} from '../components/customer360/RecordForm';
import {cLabel} from '../customer360-labels';
import '../customer360.css';
import '../crm.css';
export {CustomerForm} from '../components/CustomerOnboarding';
export {default as CustomerDetail} from './Customer360';

export default function Customers(){
 const{t,error,user,language}=useApp();
 const location=useLocation();
 const[rows,setRows]=useState<any[]>([]),[search,setSearch]=useState(''),[open,setOpen]=useState(false),[nextCursor,setNextCursor]=useState<string|null>(null),[loadingMore,setLoadingMore]=useState(false);
 const requestVersion=useRef(0);
 const emptyFilters={status:'',owner_org_id:'',country_code:'',assigned_technician_id:'',customer_type:'',license_expiry_days:''};
 const[filters,setFilters]=useState({...emptyFilters,license_expiry_days:new URLSearchParams(location.search).get('license_expiry_days')||''}),[options,setOptions]=useState<any>({owners:[],technicians:[],countries:[]});
 const updateFilter=(key:string,value:string)=>setFilters(current=>({...current,[key]:value}));
 const detailUrl=(row:any)=>{
  const target=(row.matched_targets||[]).find((item:any)=>item.kind==='ticket_number');
  if(target?.id)return `/workspace/support/${target.id}`;
  const kind=(row.matched_by||[])[0];
  const section=kind==='invoice_number'?'accounting':kind==='remote_id'?'tools':kind==='tool_serial'||kind==='device_serial'?'tools':undefined;
  return `/workspace/customers/${row.id}${section?`?section=${section}`:''}`;
 };
 const load=(cursor?:string,append=false,searchValue=search,filterValues=filters)=>{
  const request=++requestVersion.current;
  const query=new URLSearchParams();
  query.set('include_summary','true');
  query.set('limit','50');
  if(searchValue.trim())query.set('search',searchValue.trim());
  Object.entries(filterValues).forEach(([key,value])=>{if(value)query.set(key,value);});
  if(cursor)query.set('cursor',cursor);
  if(!append)setNextCursor(null);
  api('/crm/customers?'+query.toString()).then((page:any)=>{
   if(request!==requestVersion.current)return;
   setRows(current=>append?[...current,...page.items]:page.items);
   setNextCursor(page.next_cursor||null);
  }).catch(error).finally(()=>{if(request===requestVersion.current)setLoadingMore(false);});
 };
 useResourceEffect(()=>{api('/crm/search-options').then(setOptions).catch(error);},[]);
 useResourceEffect(()=>{const timer=setTimeout(load,250);return()=>{clearTimeout(timer);requestVersion.current+=1;};},[search,filters.status,filters.owner_org_id,filters.country_code,filters.assigned_technician_id,filters.customer_type,filters.license_expiry_days]);
 const loadMore=()=>{if(!nextCursor||loadingMore)return;setLoadingMore(true);load(nextCursor,true);};
 const afterCreate=()=>{
  setSearch('');setFilters(emptyFilters);
  load(undefined,false,'',emptyFilters);
  api('/crm/search-options').then(setOptions).catch(error);
 };
 return <><PageHeading title={t('crm')} subtitle={t('crm_subtitle')} action={user.permissions.includes('customer.write')&&<Button data-testid="new-customer-button" onClick={()=>setOpen(true)}><Plus size={17}/>{t('new_customer')}</Button>}/>
 {user.roles?.some((r:string)=>['admin','super_admin'].includes(r))&&['customer.read','customer.write','customer.settings.write'].every(p=>user.permissions?.includes(p))&&<p><Link className="btn secondary" to="/workspace/registrations">{language==='el'?'Αιτήσεις εγγραφής':'Registration requests'}</Link></p>}
 <div className="table-toolbar crm-search-toolbar"><SearchInput value={search} onChange={setSearch} placeholder={t('crm_search')}/><span data-testid="customer-count">{rows.length} {t('crm').toLowerCase()}</span></div>
 <div className="crm-search-filters">
  <label className="crm-search-filter"><span>{t('status')}</span><select data-testid="crm-filter-status" value={filters.status} onChange={e=>updateFilter('status',e.target.value)}><option value="">{t('all')}</option>{['lead','prospect','active','inactive','suspended','blocked','archived'].map(v=><option key={v} value={v}>{t('crm_status_'+v)}</option>)}</select></label>
  <label className="crm-search-filter"><span>{t('crm_filter_owner')}</span><select data-testid="crm-filter-owner" value={filters.owner_org_id} onChange={e=>updateFilter('owner_org_id',e.target.value)}><option value="">{t('all')}</option>{options.owners.map((o:any)=><option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
  <label className="crm-search-filter"><span>{t('country_code')}</span><select data-testid="crm-filter-country" value={filters.country_code} onChange={e=>updateFilter('country_code',e.target.value)}><option value="">{t('all')}</option>{options.countries.map((country:string)=><option key={country} value={country}>{country}</option>)}</select></label>
  <label className="crm-search-filter"><span>{t('crm_filter_technician')}</span><select data-testid="crm-filter-technician" value={filters.assigned_technician_id} onChange={e=>updateFilter('assigned_technician_id',e.target.value)}><option value="">{t('all')}</option>{options.technicians.map((tech:any)=><option key={tech.id} value={tech.id}>{tech.name}</option>)}</select></label>
  <label className="crm-search-filter"><span>{t('crm_filter_type')}</span><select data-testid="crm-filter-type" value={filters.customer_type} onChange={e=>updateFilter('customer_type',e.target.value)}><option value="">{t('all')}</option><option value="business">{t('crm_type_business')}</option><option value="individual">{t('crm_type_individual')}</option><option value="unclassified">{t('crm_type_unclassified')}</option></select></label>
  {user.permissions.includes('licenses.read')&&<label className="crm-search-filter"><span>{t('license_expiry')}</span><select data-testid="crm-filter-license-expiry" value={filters.license_expiry_days} onChange={e=>updateFilter('license_expiry_days',e.target.value)}><option value="">{t('all')}</option>{[['7','expiring_within_7_days'],['30','expiring_within_30_days'],['60','expiring_within_60_days'],['90','expiring_within_90_days'],['expired_today','expired_today']].map(([value,label])=><option key={value} value={value}>{t(label)}</option>)}</select></label>}
 </div>
 {rows.length?<><div className="table-wrap"><table><thead><tr>{['customer','status','email','country_code','owner','crm_active_licenses','crm_open_tickets','crm_filter_technician','actions'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(r=>{const owner=options.owners.find((o:any)=>o.id===r.owner_org_id)?.name||r.owner_org_id;const assigned=options.technicians.find((o:any)=>o.id===r.assigned_technician_id)?.name||'—';const target=detailUrl(r);return <tr key={r.id} data-testid={`customer-row-${r.id}`}><td><Link className="entity-link" data-testid={`customer-open-${r.id}`} to={target}><span className="entity-avatar">{r.business_name.slice(0,2).toUpperCase()}</span><span><strong>{r.business_name}</strong><small>{r.name}</small>{r.matched_by?.length>0&&<small className="crm-match-hint">{r.matched_by.map((key:string)=>t('crm_match_'+key)).join(' · ')}</small>}</span></Link></td><td><Badge value={r.status}/></td><td>{r.email}</td><td>{r.city?`${r.city}, `:''}{r.country_code}</td><td><span className="subtle-label">{r.owner_org_id==='rteq'?t('direct'):owner}</span></td><td data-testid={`crm-active-licenses-${r.id}`}>{r.crm_summary?.active_licenses??'—'}</td><td data-testid={`crm-open-tickets-${r.id}`}>{r.crm_summary?.open_tickets??'—'}</td><td>{assigned}</td><td><Link data-testid={`customer-detail-${r.id}`} className="icon-link" to={target} aria-label={t('view')}><ArrowUpRight size={18}/></Link></td></tr>})}</tbody></table></div>{nextCursor&&<div className="crm-load-more"><Button variant="secondary" data-testid="crm-load-more" disabled={loadingMore} onClick={loadMore}>{t(loadingMore?'loading':'load_more')}</Button></div>}</>:<Empty/>}
 {open&&<CustomerForm open onClose={()=>setOpen(false)} onSaved={afterCreate}/>}
 </>;
}
import DeviceMatches from '../components/DeviceMatches';
export const PortalRecords=({kind}:{kind:string})=>{
 const{user,language}=useApp();const cid=user.customer_ids?.[0];const[tab,setTab]=useState(kind),[version,setVersion]=useState(0),[editor,setEditor]=useState<any>(null);
 const [supportAccount,setSupportAccount]=useState('');
 const portalUser=user.roles?.length&&user.roles.every((r:string)=>['customer','dealer'].includes(r));
 useResourceEffect(()=>{
  let current=true;
  setSupportAccount('');
  if(kind==='tools'&&cid&&portalUser&&user.permissions?.some((p:string)=>['self.write','dealer.read'].includes(p))){
   api<any[]>('/support/request-accounts').then(accounts=>{
    if(current&&accounts.some(row=>row.id===cid))setSupportAccount(cid);
   }).catch(()=>{});
  }
  return()=>{current=false;};
 },[kind,cid,user.id,portalUser]);
 if(kind==='devices')return <Navigate to="/portal/tools" replace/>;
 if(!cid)return <Empty/>;
 return <div className="customer360"><PageHeading title={kind==='tools'?(language==='el'?'Οι συσκευές και οι άδειές μου':'My devices and licences'):kind==='vehicles'?(language==='el'?'Το γκαράζ μου':'My Garage'):cLabel(kind,language)}/>
 {kind==='tools'&&<><Renewals key={cid} cid={cid}/><DeviceMatches key={'matches-'+cid} cid={cid}/></>}
 {kind==='tools'&&<div className="c360-subnav">{['tools','updates','support-licenses','subscriptions'].map(k=><button data-testid={`portal-asset-tab-${k}`} className={tab===k?'active':''} key={k} onClick={()=>setTab(k)}>{cLabel(k,language)}</button>)}</div>}{kind==='vehicles'?<Garage key={cid} cid={cid} version={version} onEdit={(k,r)=>setEditor({kind:k,initial:r})} refresh={()=>setVersion(v=>v+1)}/>:<RecordsPanel key={cid+'-'+tab} cid={cid} kind={tab} recordActions={tab==='tools'&&supportAccount===cid?(tool:any)=>
   ['inactive','retired','transferred'].includes(tool.status)?null:
   <Link className="btn small secondary" data-testid={'device-support-'+tool.id} to="/portal/support/new" state={{cid,toolId:tool.id}}>
    {language==='el'?'Υποστήριξη συσκευής':'Device support'} <ArrowUpRight size={14}/>
   </Link>:undefined} version={version} canWrite={false} onEdit={(k,r)=>setEditor({kind:k,initial:r})} refresh={()=>setVersion(v=>v+1)}/>} {editor&&<RecordForm cid={cid} kind={editor.kind} initial={editor.initial} options={{}} onClose={()=>setEditor(null)} onSaved={()=>setVersion(v=>v+1)}/>}</div>;
};
