import React,{useEffect,useRef,useState} from 'react';
import {Bell,Check,MessageCircle} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import './StaffEventBell.css';

export function notificationDestination(event:any){
 const kind=String(event.kind||'');
 const id=encodeURIComponent(String(event.entity_id||''));
 if(kind.startsWith('event_registration.')&&id)return '/workspace/appointments?registration='+id;
 if(kind.startsWith('registration.'))return id?'/workspace/registrations/'+id:'/workspace/registrations';
 if(kind.startsWith('website_chat.')||kind.startsWith('key_quote.'))return '/workspace/messages?tab=live'+(id?'&chat='+id:'');
 if(kind.startsWith('support.')||kind.startsWith('support_customer_reply'))return id?'/workspace/support/'+id:'/workspace/support';
 if(kind.startsWith('file.')||kind.startsWith('file_order.')||kind.startsWith('file_service.')||kind.startsWith('tuning.'))
  return id?'/workspace/files/'+id:'/workspace/files';
 if(kind.startsWith('shop.order')||kind.startsWith('checkout.')||kind.startsWith('order.'))return id?'/workspace/shop/orders?order='+id:'/workspace/shop/orders';
 if(kind.startsWith('shop.')||kind.startsWith('checkout.')||kind.startsWith('order.')||kind.startsWith('catalogue.')||kind.startsWith('inventory.'))
  return '/workspace/shop';
 if(kind.startsWith('sales.')||kind.startsWith('loyalty.'))return '/workspace/sales';
 if(kind.startsWith('finance.')||kind.startsWith('invoice.')||kind.startsWith('payment.')||kind.startsWith('payments.')||kind.startsWith('refund.'))return '/workspace/finance';
 if(kind.startsWith('customer.')||kind.startsWith('customer360.')||kind.startsWith('customer_note')||
    kind.startsWith('licenses.')||kind.startsWith('license.'))return '/workspace/customers';
 if(kind.startsWith('remote.')||kind.startsWith('remote_session.'))return id?'/workspace/remote?request='+id:'/workspace/remote';
 return '/workspace/notifications?event='+encodeURIComponent(String(event.id||''));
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
