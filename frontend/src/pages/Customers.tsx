import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {Link,Navigate} from 'react-router-dom';
import {ArrowUpRight,Plus} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {PageHeading,Button,SearchInput,Badge,Empty} from '../components/Elements';
import {CustomerForm} from '../components/CustomerOnboarding';
import {RecordsPanel} from '../components/customer360/RecordsPanel';
import {RecordForm} from '../components/customer360/RecordForm';
import {cLabel} from '../customer360-labels';
import '../customer360.css';
export {CustomerForm} from '../components/CustomerOnboarding';
export {default as CustomerDetail} from './Customer360';

export default function Customers(){
 const{t,error,user}=useApp();const[rows,setRows]=useState<any[]>([]),[search,setSearch]=useState(''),[open,setOpen]=useState(false);
 const load=()=>api('/customers?search='+encodeURIComponent(search)).then(setRows).catch(error);
 useResourceEffect(()=>{const timer=setTimeout(load,250);return()=>clearTimeout(timer);},[search]);
 const afterCreate=()=>{setSearch('');api('/customers').then(setRows).catch(error);};
 return <><PageHeading title={t('crm')} subtitle={t('crm_subtitle')} action={user.permissions.includes('customer.write')&&<Button data-testid="new-customer-button" onClick={()=>setOpen(true)}><Plus size={17}/>{t('new_customer')}</Button>}/>
 <div className="table-toolbar"><SearchInput value={search} onChange={setSearch} placeholder={t('crm_search')}/><span data-testid="customer-count">{rows.length} {t('crm').toLowerCase()}</span></div>
 {rows.length?<div className="table-wrap"><table><thead><tr>{['customer','status','email','country_code','owner','actions'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} data-testid={`customer-row-${r.id}`}><td><Link className="entity-link" data-testid={`customer-open-${r.id}`} to={`/workspace/customers/${r.id}`}><span className="entity-avatar">{r.business_name.slice(0,2).toUpperCase()}</span><span><strong>{r.business_name}</strong><small>{r.name}</small></span></Link></td><td><Badge value={r.status}/></td><td>{r.email}</td><td>{r.city?`${r.city}, `:''}{r.country_code}</td><td><span className="subtle-label">{r.owner_org_id==='rteq'?t('direct'):r.owner_org_id}</span></td><td><Link data-testid={`customer-detail-${r.id}`} className="icon-link" to={`/workspace/customers/${r.id}`} aria-label={t('view')}><ArrowUpRight size={18}/></Link></td></tr>)}</tbody></table></div>:<Empty/>}
 {open&&<CustomerForm open onClose={()=>setOpen(false)} onSaved={afterCreate}/>}</>;
}

export const PortalRecords=({kind}:{kind:string})=>{
 const{user,language}=useApp();const cid=user.customer_ids?.[0];const[tab,setTab]=useState(kind),[version,setVersion]=useState(0),[editor,setEditor]=useState<any>(null);
 if(kind==='devices')return <Navigate to="/portal/tools" replace/>;
 if(!cid)return <Empty/>;
 return <div className="customer360"><PageHeading title={cLabel(kind,language)}/>{kind==='tools'&&<div className="c360-subnav">{['tools','updates','support-licenses','subscriptions'].map(k=><button data-testid={`portal-asset-tab-${k}`} className={tab===k?'active':''} key={k} onClick={()=>setTab(k)}>{cLabel(k,language)}</button>)}</div>}<RecordsPanel cid={cid} kind={kind==='vehicles'?'vehicles':tab} version={version} canWrite={kind==='vehicles'} onEdit={(k,r)=>setEditor({kind:k,initial:r})} refresh={()=>setVersion(v=>v+1)}/>{editor&&<RecordForm cid={cid} kind={editor.kind} initial={editor.initial} options={{}} onClose={()=>setEditor(null)} onSaved={()=>setVersion(v=>v+1)}/>}</div>;
};