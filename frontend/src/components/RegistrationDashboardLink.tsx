import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';

export default function RegistrationDashboardLink(){
 const{user,language}=useApp();const el=language==='el';
 const[count,setCount]=useState<number|null>(null);
 const allowed=Boolean(user?.roles?.some((r:string)=>['admin','super_admin'].includes(r))&&['customer.read','customer.write','customer.settings.write'].every(p=>user?.permissions?.includes(p)));
 useResourceEffect(()=>{if(!allowed)return;let live=true;let busy=false;
 const refresh=()=>{if(busy)return;busy=true;api('/customer-registration-requests/count').then(data=>{if(live)setCount(data.pending_count);}).catch(()=>{if(live)setCount(null);}).finally(()=>{busy=false;});};
 refresh();const timer=window.setInterval(refresh,30000);return()=>{live=false;window.clearInterval(timer);};
 },[allowed,user?.id]);
 if(!allowed)return null;
 return <section className="workspace-section" data-testid="dashboard-registration-requests"><div className="section-header"><h2>{el?'Νέες εγγραφές':'New registrations'} <span>{count===null?'—':count}</span></h2><Link to="/workspace/registrations">{el?'Έλεγχος αιτήσεων':'Review requests'}</Link></div></section>;
}
