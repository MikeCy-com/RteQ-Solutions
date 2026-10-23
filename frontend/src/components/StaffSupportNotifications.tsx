import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {Bell,Check,ArrowUpRight} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,DateText} from './Elements';

export default function StaffSupportNotifications(){
 const{language,error}=useApp();const[rows,setRows]=useState<any[]>([]);
 const load=()=>api('/staff/support-notifications').then(setRows).catch(error);
 useResourceEffect(()=>{load();const timer=window.setInterval(load,60000);return()=>window.clearInterval(timer);},[]);
 if(!rows.length)return null;
 const greek=language==='el';
 return <section className="activity-section operations-panel" data-testid="staff-support-notifications">
  <div className="section-header"><h2><Bell size={17}/>{greek?'Νέες απαντήσεις πελατών':'Customer replies'}<span>{rows.filter(row=>!row.read_at).length}</span></h2></div>
  <div className="operations-row-list">{rows.map(row=><article className="file-order-notice" key={row.id} data-testid={`staff-support-notification-${row.id}`}>
   <span><strong>{row.customer_name}</strong><small>{greek?'Απάντησε στο αίτημα υποστήριξης':'Replied to support request'} · {row.ticket_no} · <DateText value={row.created_at}/></small></span>
   <Link className="btn secondary small" data-testid={`open-staff-support-${row.id}`} to={`/workspace/support/${encodeURIComponent(row.ticket_id)}`}>{greek?'Άνοιγμα αιτήματος':'Open ticket'}<ArrowUpRight size={14}/></Link>
   {!row.read_at&&<Button variant="secondary small" data-testid={`read-staff-support-${row.id}`} onClick={()=>api(`/staff/support-notifications/${encodeURIComponent(row.id)}/read`,'POST').then(load).catch(error)}><Check size={14}/>{greek?'Διαβάστηκε':'Mark read'}</Button>}
  </article>)}</div>
 </section>;
}
