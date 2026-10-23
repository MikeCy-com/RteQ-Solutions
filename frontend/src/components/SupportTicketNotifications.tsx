import React,{useState} from 'react';
import {ArrowUpRight,Bell,Check} from 'lucide-react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Button,DateText} from './Elements';
import './support-ticket-notifications.css';

export default function SupportTicketNotifications(){
 const{language,user,error}=useApp(),greek=language==='el';
 const[rows,setRows]=useState<any[]>([]);
 const load=()=>api('/portal/notifications').then((all:any[])=>setRows(all.filter(row=>row.kind==='support_ticket_reply'))).catch(error);
 useResourceEffect(()=>{load();},[user.id]);
 if(!rows.length)return null;
 return <section className="support-ticket-notifications" data-testid="portal-support-notifications">
  <div className="support-ticket-notifications-heading"><h2><Bell size={17}/>{greek?'Ενημερώσεις υποστήριξης':'Support updates'}</h2><span>{rows.filter(row=>!row.read_by?.includes(user.id)).length}</span></div>
  <div className="support-ticket-notifications-list">{rows.map(row=><article key={row.id} data-testid={`support-ticket-notification-${row.id}`}>
   <div><strong>{row.ticket_no||row.title}</strong>{row.subject&&<span>{row.subject}</span>}<small><DateText value={row.created_at}/></small></div>
   <Link to={`/portal/support/${encodeURIComponent(row.ticket_id)}`} aria-label={greek?'Άνοιγμα αιτήματος':'Open support request'}><ArrowUpRight size={15}/></Link>
   {!row.read_by?.includes(user.id)&&<Button variant="secondary small" data-testid={`read-support-notification-${row.id}`} onClick={()=>api(`/customers/${encodeURIComponent(row.customer_id)}/360/notifications/${encodeURIComponent(row.id)}/read`,'POST').then(load).catch(error)}><Check size={14}/>{greek?'Διαβάστηκε':'Mark read'}</Button>}
  </article>)}</div>
 </section>;
}
