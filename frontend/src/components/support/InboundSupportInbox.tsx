import React, {useState} from 'react';
import {ArrowUpRight, Mail, RefreshCw, Search, TicketCheck} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Badge, Button, DateText, Empty, Field, Notice} from '../Elements';
import './inbound-support.css';

type Customer = {id:string;business_name?:string;name?:string;email?:string};
type InboundEmail = {id:string;sender_email:string;sender_name:string;subject:string;text_body:string;received_at:string;status:string;ticket_id?:string;customer_matches:Customer[]};

export default function InboundSupportInbox(){
 const {language,error}=useApp();
 const el=language==='el';
 const [configured,setConfigured]=useState<boolean|null>(null);
 const [rows,setRows]=useState<InboundEmail[]>([]);
 const [choices,setChoices]=useState<Record<string,string>>({});
 const [queries,setQueries]=useState<Record<string,string>>({});
 const [searchRows,setSearchRows]=useState<Record<string,Customer[]>>({});
 const [ticketIds,setTicketIds]=useState<Record<string,string>>({});
 const [categories,setCategories]=useState<Record<string,string>>({});
 const [priorities,setPriorities]=useState<Record<string,string>>({});
 const [reasons,setReasons]=useState<Record<string,string>>({});
 const [busy,setBusy]=useState<string>('');
 const load=async()=>{
  try{
   const [status,emails]:any[]=await Promise.all([api('/support/inbound-email/status'),api('/support/inbound-emails')]);
   setConfigured(Boolean(status.configured));setRows(emails);
   setChoices(old=>{const next={...old};for(const row of emails){if(!next[row.id]&&row.customer_matches?.length===1)next[row.id]=row.customer_matches[0].id;}return next;});
  }catch(e){error(e);}
 };
 useResourceEffect(()=>{void load();},[]);
 const searchCustomers=async(row:InboundEmail)=>{
  const term=(queries[row.id]||row.sender_email).trim();
  if(!term)return;
  setBusy('search:'+row.id);
  try{const matches:any=await api(`/customers?search=${encodeURIComponent(term)}&limit=30&include_summary=false`);setSearchRows(old=>({...old,[row.id]:matches}));}
  catch(e){error(e);}
  finally{setBusy('');}
 };
 const createTicket=async(row:InboundEmail)=>{
  const customerId=choices[row.id];if(!customerId)return;
  setBusy(row.id);
  try{
   await api(`/support/inbound-emails/${row.id}/ticket`,'POST',{
    customer_id:customerId,subject:row.subject.length>=3?row.subject.slice(0,200):'Email support request',
    category:categories[row.id]||'technical',priority:priorities[row.id]||'normal',
   });
   toast.success(el?'Δημιουργήθηκε αίτημα υποστήριξης':'Support ticket created');
   setRows(old=>old.filter(item=>item.id!==row.id));
   void load();
  }catch(e){error(e);}
  finally{setBusy('');}
 };
 const linkTicket=async(row:InboundEmail)=>{
  const ticketId=(ticketIds[row.id]||'').trim();if(!ticketId)return;
  setBusy(row.id);
  try{await api(`/support/inbound-emails/${row.id}/link-ticket`,'POST',{ticket_id:ticketId});toast.success(el?'Το email συνδέθηκε με το αίτημα':'Email linked to ticket');setRows(old=>old.filter(item=>item.id!==row.id));void load();}
  catch(e){error(e);}
  finally{setBusy('');}
 };
 const reject=async(row:InboundEmail)=>{
  const reason=(reasons[row.id]||'').trim();if(reason.length<5)return;
  setBusy(row.id);
  try{await api(`/support/inbound-emails/${row.id}/reject`,'POST',{reason});toast.success(el?'Το μήνυμα απορρίφθηκε με αιτιολογία':'Message rejected with a reason');setRows(old=>old.filter(item=>item.id!==row.id));void load();}
  catch(e){error(e);}
  finally{setBusy('');}
 };
 return <section className="workspace-section inbound-support-inbox" data-testid="inbound-support-inbox">
  <div className="section-header"><h2><Mail size={17}/>{el?'Μηνύματα υποστήριξης email':'Email support messages'} <span>{rows.length}</span></h2><Button variant="secondary small" data-testid="inbound-email-refresh" onClick={()=>void load()}><RefreshCw size={14}/>{el?'Ανανέωση':'Refresh'}</Button></div>
  {!configured&&<div className="inbound-support-setup"><Notice>{el?'Η εισερχόμενη υποστήριξη email δεν είναι ενεργή. Απαιτείται συνδεδεμένο webhook παρόχου και μυστικό υπογραφής τουλάχιστον 32 χαρακτήρων.':'Inbound email is not active. Configure a connected provider webhook and a signing secret of at least 32 characters to receive messages.'}</Notice><small>{el?'Αυτή η ρύθμιση δεν είναι το SMTP relay εξερχόμενης αλληλογραφίας.':'This is separate from the outbound SMTP relay.'}</small></div>}
  {rows.length?rows.map(row=>{
   const matches=[...(row.customer_matches||[]),...(searchRows[row.id]||[])].filter((customer,index,all)=>all.findIndex(item=>item.id===customer.id)===index);
   return <article className="inbound-email-card" key={row.id} data-testid={`inbound-email-${row.id}`}>
    <div className="inbound-email-heading"><div><strong>{row.subject}</strong><small>{row.sender_name?`${row.sender_name} · `:''}{row.sender_email} · <DateText value={row.received_at}/></small></div><Badge value={row.status}/></div>
    <pre className="inbound-email-body">{row.text_body}</pre>
    <div className="inbound-email-actions">
     <div className="inbound-customer-picker"><Field label={el?'Σύνδεση με πελάτη':'Match customer'}><select data-testid={`inbound-customer-${row.id}`} value={choices[row.id]||''} onChange={event=>setChoices(old=>({...old,[row.id]:event.target.value}))}><option value="">{el?'Επιλέξτε πελάτη':'Select a customer'}</option>{matches.map(customer=><option key={customer.id} value={customer.id}>{customer.business_name||customer.name} · {customer.email||customer.id}</option>)}</select></Field><div className="inbound-customer-search"><input aria-label={el?'Αναζήτηση πελάτη':'Search customers'} placeholder={el?'Όνομα ή email':'Name or email'} value={queries[row.id]??row.sender_email} onChange={event=>setQueries(old=>({...old,[row.id]:event.target.value}))}/><Button variant="secondary small" disabled={busy==='search:'+row.id} onClick={()=>void searchCustomers(row)}><Search size={14}/>{el?'Αναζήτηση':'Search'}</Button></div></div>
     <div className="inbound-create-ticket"><Field label={el?'Κατηγορία':'Category'}><select value={categories[row.id]||'technical'} onChange={event=>setCategories(old=>({...old,[row.id]:event.target.value}))}><option value="technical">{el?'Τεχνική':'Technical'}</option><option value="sales">{el?'Πωλήσεις':'Sales'}</option></select></Field><Field label={el?'Προτεραιότητα':'Priority'}><select value={priorities[row.id]||'normal'} onChange={event=>setPriorities(old=>({...old,[row.id]:event.target.value}))}><option value="normal">{el?'Κανονική':'Normal'}</option><option value="high">{el?'Υψηλή':'High'}</option><option value="urgent">{el?'Επείγουσα':'Urgent'}</option></select></Field><Button data-testid={`inbound-create-ticket-${row.id}`} disabled={busy===row.id||!choices[row.id]} onClick={()=>void createTicket(row)}><TicketCheck size={15}/>{el?'Δημιουργία αιτήματος':'Create ticket'}</Button></div>
     <div className="inbound-link-ticket"><Field label={el?'Υπάρχον αίτημα':'Existing ticket ID'}><input value={ticketIds[row.id]||''} onChange={event=>setTicketIds(old=>({...old,[row.id]:event.target.value}))} placeholder="RT-…"/></Field><Button variant="secondary" disabled={busy===row.id||!ticketIds[row.id]?.trim()} onClick={()=>void linkTicket(row)}><ArrowUpRight size={14}/>{el?'Σύνδεση':'Link to ticket'}</Button></div>
    </div>
    <div className="inbound-reject-row"><Field label={el?'Αιτιολογία απόρριψης':'Reason to reject'}><input data-testid={`inbound-reject-reason-${row.id}`} value={reasons[row.id]||''} onChange={event=>setReasons(old=>({...old,[row.id]:event.target.value}))} maxLength={1000} minLength={5}/></Field><Button variant="secondary small" data-testid={`inbound-reject-${row.id}`} disabled={busy===row.id||(reasons[row.id]||'').trim().length<5} onClick={()=>void reject(row)}>{el?'Απόρριψη':'Reject message'}</Button></div>
   </article>;
  }):<Empty title={el?'Δεν υπάρχουν μηνύματα σε αναμονή':'No messages awaiting review'} detail={el?'Νέα μηνύματα πελατών θα εμφανιστούν εδώ όταν ρυθμιστεί ο πάροχος.':'Customer messages will appear here after the inbound provider is configured.'}/>}
  <p className="inbound-support-policy">{el?'Τα μηνύματα είναι απλό κείμενο και απαιτούν έλεγχο από την ομάδα. Η ταυτότητα αποστολέα δεν επαληθεύεται από το email. Δεν αποστέλλεται μήνυμα στον πελάτη κατά τη σύνδεση ή τη δημιουργία αιτήματος.':'Messages are plain text and require staff review. Email sender identity is not verified. Linking or creating a ticket does not send a message to the customer.'}</p>
 </section>;
}
