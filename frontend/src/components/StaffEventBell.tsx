import React,{useEffect,useRef,useState} from 'react';
import {Bell,Check,MessageCircle} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import './StaffEventBell.css';

export function notificationDestination(event:any):string{
 const kind=String(event.kind||'').toLowerCase();
 const id=String(event.entity_id||'');
 const customer=String(event.customer_id||'');
 const encoded=id?encodeURIComponent(id):'';
 const cid=customer?encodeURIComponent(customer):'';
 const fallback='/workspace/notifications?event='+encodeURIComponent(String(event.id||''));
 if(kind.startsWith('customer.registration_match')||kind.startsWith('registration.match'))
  return encoded?'/workspace/registrations?matches=1&match='+encoded:fallback;
 if(kind.startsWith('customer.registration_match'))
  return encoded?'/workspace/registrations?matches=1&match='+encoded:fallback;
 if(kind.startsWith('customer.registration_')||kind.startsWith('registration.'))
  return encoded?'/workspace/registrations?review='+encoded:fallback;
 if(kind.startsWith('website_chat.')||kind.startsWith('key_quote.'))
  return encoded?'/workspace/messages?tab=live&chat='+encoded:fallback;
 if(kind.startsWith('support.')||kind==='support_customer_reply'||kind.startsWith('support_ticket_'))
  return encoded?'/workspace/support/'+encoded:fallback;
 if(kind.startsWith('file_order.')||kind.startsWith('file.')||kind.startsWith('tuning.'))
  return encoded?'/workspace/files/'+encoded:fallback;
 if(kind.startsWith('shop.order')||kind.startsWith('checkout.')||kind.startsWith('order.'))
  return encoded?'/workspace/shop/orders?order='+encoded:fallback;
 if(kind==='customer_note_mention'||kind==='customer_note_reminder')
  return cid?'/workspace/customers/'+cid+'?section=notes'+(encoded?'&note='+encoded:''):fallback;
 if(kind.startsWith('customer.')||kind.startsWith('customer360.'))
  return encoded?'/workspace/customers/'+encoded:fallback;
 if(kind.startsWith('licenses.')||kind.startsWith('license.'))
  return cid?'/workspace/customers/'+cid+'?section=licenses':fallback;
 if(kind.startsWith('sales.quote.'))
  return encoded?'/workspace/sales/quotes?quote='+encoded:fallback;
 if(kind.startsWith('website.enquiry.')||kind.startsWith('contact.enquiry.'))
  return encoded?'/workspace/messages?tab=website&enquiry='+encoded:fallback;
 if(kind.startsWith('remote.'))
  return encoded?'/workspace/remote?request='+encoded:fallback;
 // Unknown events must never silently bounce users to Dashboard. Show the
 // exact secured notification record until a dedicated entity route exists.
 return fallback;
}
export default function StaffEventBell(){
 const {language}=useApp(),greek=language==='el',navigate=useNavigate();
 const[items,setItems]=useState<any[]>([]),[open,setOpen]=useState(false);const seen=useRef<Set<string>|null>(null);
 useEffect(()=>{let mounted=true;const load=async()=>{try{
   const result=await api<any>('/staff/event-notifications');
   if(!mounted)return;
   const next=result.items||[];
   if(seen.current){const fresh=next.filter((row:any)=>row.unread&&!seen.current?.has(row.id));if(fresh.length)toast.info(greek?'Νέες ειδοποιήσεις στο RTEQ OS':'New RTEQ OS notifications',{description:fresh.length===1?fresh[0].summary:undefined});}
   seen.current=new Set(next.map((row:any)=>row.id));setItems(next);
  }catch{/* Do not interrupt the workspace when the bell cannot sync. */}};
  void load();const timer=window.setInterval(load,25000);return()=>{mounted=false;window.clearInterval(timer);};
 },[greek]);
 const unread=items.filter(row=>row.unread).length;
 const openEvent=async(row:any)=>{try{await api('/staff/event-notifications/'+row.id+'/read','POST');setItems(old=>old.map(item=>item.id===row.id?{...item,unread:false}:item));}catch{/* Navigation remains available. */}setOpen(false);navigate(notificationDestination(row));};
 return <div className="staff-event-bell">
  <button type="button" className="staff-event-trigger" data-testid="staff-notification-bell" aria-label={greek?'Ειδοποιήσεις':'Notifications'} aria-expanded={open} onClick={()=>setOpen(!open)}><Bell size={18}/>{unread>0&&<span>{Math.min(unread,99)}</span>}</button>
  {open&&<div className="staff-event-dropdown" role="region" aria-label={greek?'Πρόσφατες ειδοποιήσεις':'Recent notifications'}><header><strong>{greek?'Ειδοποιήσεις':'Notifications'}</strong><button onClick={()=>setOpen(false)} aria-label={greek?'Κλείσιμο':'Close'}>×</button></header><div className="staff-event-list">{items.length?items.slice(0,20).map(row=><button className={row.unread?'unread':''} key={row.id} type="button" onClick={()=>void openEvent(row)}><span className="staff-event-dot"/><div><strong>{row.summary}</strong><small>{row.kind.replaceAll('.',' · ')} · {new Date(row.created_at).toLocaleString(greek?'el-CY':'en-GB')}</small></div>{row.unread&&<Check size={13}/>}</button>):<p>{greek?'Δεν υπάρχουν νέες ειδοποιήσεις.':'No notifications yet.'}</p>}</div></div>}
 </div>;
}
