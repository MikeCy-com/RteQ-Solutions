import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {Bell,Check,ArrowUpRight} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,DateText} from './Elements';

export default function StaffNoteNotifications(){
 const{language,error}=useApp();const[rows,setRows]=useState<any[]>([]);
 const load=()=>api('/staff/notifications').then(setRows).catch(error);
 useResourceEffect(()=>{load();const timer=window.setInterval(load,60000);return()=>window.clearInterval(timer);},[]);
 if(!rows.length)return null;
 const greek=language==='el';
 return <section className="activity-section operations-panel" data-testid="staff-note-notifications">
  <div className="section-header"><h2><Bell size={17}/>{greek?'Ιδιωτικές σημειώσεις':'Private note reminders and mentions'}<span>{rows.filter(row=>!row.read_at).length}</span></h2></div>
  <div className="operations-row-list">{rows.map(row=><article className="file-order-notice" key={row.id} data-testid={`staff-note-notification-${row.id}`}>
   <span><strong>{row.customer_name}</strong><small>{row.kind==='customer_note_mention'?(greek?'Σε ανέφεραν σε ιδιωτική σημείωση':'You were mentioned in a private note'):(greek?'Εκκρεμεί υπενθύμιση ιδιωτικής σημείωσης':'A private note reminder is due')} · <DateText value={row.created_at}/></small></span>
   <Link className="btn secondary small" data-testid={`open-staff-note-${row.id}`} to={`/workspace/customers/${encodeURIComponent(row.customer_id)}?section=notes`}>{greek?'Άνοιγμα σημειώσεων':'Open notes'}<ArrowUpRight size={14}/></Link>
   {!row.read_at&&<Button variant="secondary small" data-testid={`read-staff-note-${row.id}`} onClick={()=>api(`/staff/notifications/${encodeURIComponent(row.id)}/read`,'POST').then(load).catch(error)}><Check size={14}/>{greek?'Διαβάστηκε':'Mark read'}</Button>}
  </article>)}</div>
 </section>;
}
