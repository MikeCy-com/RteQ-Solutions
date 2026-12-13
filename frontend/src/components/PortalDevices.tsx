import React,{useEffect,useState} from 'react';
import {Link,useLocation,useNavigate} from 'react-router-dom';
import {ArrowUpRight} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {cLabel} from '../customer360-labels';
import {canRequestSupport} from '../support-access';
import {Button,Notice,PageHeading} from './Elements';
import {RecordsPanel} from './customer360/RecordsPanel';
import DeviceMatches from './DeviceMatches';
import {Renewals} from './LicenceRenewals';
import {AccountActivity} from './AccountActivity';
import './portal-devices.css';

type Account={id:string;name:string;tools:boolean;licences:boolean;support:boolean};

export default function PortalDevices(){
 const {user,language,t}=useApp();
 const location=useLocation(),navigate=useNavigate();
 const [list,setList]=useState<Account[]|null>(null),[failed,setFailed]=useState(false),[retry,setRetry]=useState(0);
 const el=language==='el';
 const preference=location.state as {deviceAccount?:string;deviceTab?:string}|null;
 useEffect(()=>{
  let live=true;setList(null);setFailed(false);
  api<Account[]>('/portal/device-accounts').then(rows=>{if(live)setList(rows);})
   .catch(()=>{if(live)setFailed(true);});
  return()=>{live=false;};
 },[user.id,retry]);
 const account=preference?.deviceAccount?list?.find(row=>row.id===preference.deviceAccount):
  list?.find(row=>row.id===user.customer_ids?.[0])||list?.[0];
 const tabs=[...(account?.tools?['tools']:[]),...(account?.licences?['updates','support-licenses','subscriptions']:[])];
 const tab=tabs.find(key=>key===preference?.deviceTab)||tabs[0];
 const choose=(deviceAccount:string,deviceTab?:string)=>navigate(location.pathname,{replace:true,state:{deviceAccount,deviceTab}});
 const canRequest=canRequestSupport(user)&&!!account?.support;
 const duplicate=(row:Account)=>list?.some(other=>other.id!==row.id&&other.name===row.name);
 return <div className="customer360 portal-device-hub">
  <PageHeading title={el?'Οι συσκευές και οι άδειές μου':'My devices and licences'}/>
  {failed?<Notice>{el?'Δεν φορτώθηκαν οι λογαριασμοί.':'Could not load your accounts.'}
    <Button variant="secondary small" onClick={()=>setRetry(value=>value+1)}>{el?'Επανάληψη':'Retry'}</Button></Notice>:
   !list?<p role="status">{t('loading')}</p>:!account&&list.length>0?<Notice>
    {el?'Ο επιλεγμένος λογαριασμός δεν είναι διαθέσιμος.':'The selected account is no longer available.'}
    <Button variant="secondary small" onClick={()=>navigate(location.pathname,{replace:true,state:null})}>
     {el?'Οι λογαριασμοί μου':'View my accounts'}</Button>
   </Notice>:!account?<Notice>{el?'Δεν υπάρχει πρόσβαση σε συσκευές ή άδειες.':'You do not have device or licence access on any account.'}</Notice>:<>
    <div className="device-account">
     {list.length>1?<label>{el?'Λογαριασμός':'Account'}
      <select data-testid="device-account" value={account.id} onChange={event=>choose(event.target.value)}>
       {list.map(row=><option key={row.id} value={row.id}>{row.name}{duplicate(row)?' · '+row.id.slice(-8):''}</option>)}
      </select>
     </label>:<strong>{account.name}</strong>}
     {canRequest&&<Link className="btn secondary small" data-testid="account-support" to="/portal/support/new"
      state={{cid:account.id,fromDevices:true,deviceTab:tab}}>{el?'Αίτημα υποστήριξης':'Request support'} <ArrowUpRight size={14}/></Link>}
    </div>
    <AccountActivity key={account.id} cid={account.id} register={account.tools&&canRequest}/>
    {account.licences&&<Renewals key={'renew-'+account.id} cid={account.id} canRequest={canRequest} deviceTab={tab}/>}
    {account.tools&&user.customer_ids?.includes(account.id)&&<DeviceMatches key={'matches-'+account.id} cid={account.id}/>}
    <div className="c360-subnav">{tabs.map(key=><button type="button" data-testid={'portal-asset-tab-'+key} aria-pressed={tab===key}
      key={key} className={tab===key?'active':''} onClick={()=>choose(account.id,key)}>{cLabel(key,language)}</button>)}</div>
    <RecordsPanel key={JSON.stringify([account.id,tab])} cid={account.id} kind={tab} version={0} canWrite={false}
     showLicences={account.licences} onEdit={()=>{}} refresh={()=>{}}
     recordActions={tab==='tools'&&canRequest?(tool:any)=>['inactive','retired','transferred'].includes(tool.status)?null:
      <Link className="btn small secondary" data-testid={'device-support-'+tool.id} to="/portal/support/new"
       state={{cid:account.id,toolId:tool.id,fromDevices:true,deviceTab:tab}}>
       {el?'Υποστήριξη συσκευής':'Device support'} <ArrowUpRight size={14}/>
      </Link>:undefined}/>
   </>}
 </div>;
}
