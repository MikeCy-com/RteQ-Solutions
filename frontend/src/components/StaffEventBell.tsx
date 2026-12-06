import React,{useState} from 'react';
import {Bell,Check,CheckCheck,MessageCircle,Settings2} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import './StaffEventBell.css';

type StaffAlert={id:string;kind:string;entity_id?:string;summary:string;created_at?:string;unread:boolean;category?:string;action_path?:string};

export function notificationDestination(event:StaffAlert){
 const kind=String(event.kind||'');
 const id=encodeURIComponent(String(event.entity_id||''));
 if(event.action_path?.startsWith('/workspace/')&&!event.action_path.startsWith('//'))return event.action_path;
 if(kind.startsWith('event_registration.')&&id)return '/workspace/appointments?registration='+id;
 if(kind.startsWith('registration.'))return id?'/workspace/registrations/'+id:'/workspace/registrations';
 if(kind.startsWith('shop.order')||kind.startsWith('checkout.')||kind.startsWith('order.'))return id?'/workspace/shop/orders?order='+id:'/workspace/shop/orders';
 if(kind==='operational_alert')return '/workspace/settings?tab=operations_alerts';
 if(kind.startsWith('website_chat.')||kind.startsWith('key_quote.'))return '/workspace/messages?tab=live'+(id?'&chat='+id:'');
 if(kind.startsWith('support.')||kind==='support_customer_reply')return id?'/workspace/support/'+id:'/workspace/support';
 if(kind.startsWith('file.')||kind.startsWith('file_order.')||kind.startsWith('file_service.')||kind.startsWith('tuning.'))
  return id?'/workspace/files/'+id:'/workspace/files';
 if(['shop.','checkout.','order.','catalogue.','inventory.','pos.'].some(x=>kind.startsWith(x)))return '/workspace/shop';
 if(kind.startsWith('sales.')||kind.startsWith('loyalty.'))return '/workspace/sales';
 if(['finance.','invoice.','payment.','payments.','refund.'].some(x=>kind.startsWith(x)))return '/workspace/finance';
 if(['customer.','customer360.','customer_note','licenses.','license.','crm.'].some(x=>kind.startsWith(x)))return '/workspace/customers';
 if(kind.startsWith('remote.')||kind.startsWith('remote_session.'))return id?'/workspace/remote?request='+id:'/workspace/remote';
 if(['cms.','events.','event.','marketing.','knowledge.'].some(x=>kind.startsWith(x)))return '/workspace/website';
 if(kind.startsWith('security.'))return '/workspace/settings?tab=security';
 return '/workspace/notifications?event='+encodeURIComponent(String(event.id||''));
}

export default function StaffEventBell(){
 const {language,user}=useApp(),greek=language==='el',navigate=useNavigate();
 const[items,setItems]=useState<StaffAlert[]>([]),[open,setOpen]=useState(false);
 const[unreadOnly,setUnreadOnly]=useState(false),[busy,setBusy]=useState(false);
 const accountId=user?.id;
 useResourceEffect(()=>{
  let mounted=true,inFlight=false;
  let seen:Set<string>|null=null;
  setItems(()=>[]);setOpen(false);
  const load=async()=>{
   if(inFlight)return;
   inFlight=true;
   try{
    const result=await api<{items:StaffAlert[]}>('/staff/event-notifications');
    if(!mounted)return;
    const next=result.items||[];
    if(seen){
     const fresh=next.filter(row=>row.unread&&!seen?.has(row.id));
     if(fresh.length)toast.info(greek?'Νέες ειδοποιήσεις στο RTEQ OS':'New RTEQ OS notifications',
      {description:fresh.length===1?fresh[0].summary:undefined});
    }
    seen=new Set(next.map(row=>row.id));setItems(next);
   }catch{/* A transient inbox outage must not interrupt the workspace. */}
   finally{inFlight=false;}
  };
  void load();
  const timer=window.setInterval(()=>{if(document.visibilityState!=='hidden')void load();},25000);
  const onVisible=()=>{if(document.visibilityState==='visible')void load();};
  document.addEventListener('visibilitychange',onVisible);
  return()=>{mounted=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',onVisible);};
 },[accountId,greek]);
 const unread=items.filter(row=>row.unread).length;
 const visible=unreadOnly?items.filter(row=>row.unread):items;
 const markAll=async()=>{
  if(busy)return;
  setBusy(true);
  try{
   await api('/staff/event-notifications/read-all','POST');
   setItems(old=>old.map(row=>({...row,unread:false})));
  }catch{
   toast.error(greek?'Δεν ήταν δυνατή η ενημέρωση των ειδοποιήσεων.':'Could not update the notifications.');
  }finally{setBusy(false);}
 };
 const openEvent=async(row:StaffAlert)=>{
  if(busy)return;
  {
   try{
    await api('/staff/event-notifications/'+encodeURIComponent(row.id)+'/read','POST');
    setItems(old=>old.map(item=>item.id===row.id?{...item,unread:false}:item));
   }catch{
    // The server checks live permissions again. Do not navigate to a
    // potentially revoked sensitive resource when the read is denied.
    toast.error(greek?'Η ειδοποίηση δεν είναι πλέον διαθέσιμη.':'This notification is no longer available.');
    return;
   }
  }
  setOpen(false);
  navigate(notificationDestination(row));
 };
 return <div className="staff-event-bell">
  <button type="button" className="staff-event-trigger" data-testid="staff-notification-bell"
   aria-label={greek?'Ειδοποιήσεις':'Notifications'} aria-expanded={open}
   onClick={()=>setOpen(!open)}><Bell size={18}/>{unread>0&&<span>{Math.min(unread,99)}</span>}</button>
  {open&&<div className="staff-event-dropdown" role="region" aria-label={greek?'Πρόσφατες ειδοποιήσεις':'Recent notifications'}>
   <header><strong>{greek?'Ειδοποιήσεις':'Notifications'}</strong>
    <button onClick={()=>setOpen(false)} aria-label={greek?'Κλείσιμο':'Close'}>×</button></header>
   <div className="staff-event-actions">
    <button type="button" data-testid="staff-notifications-filter" onClick={()=>setUnreadOnly(value=>!value)}>
     {unreadOnly?(greek?'Όλες':'All'):(greek?'Μη αναγνωσμένες':'Unread')} ({unread})
    </button>
    <button type="button" data-testid="staff-notifications-read-all" disabled={!unread||busy}
      onClick={()=>void markAll()}><CheckCheck size={14}/>{greek?'Όλα διαβάστηκαν':'Mark all read'}</button>
    <button type="button" aria-label={greek?'Ρυθμίσεις ειδοποιήσεων':'Notification settings'}
      data-testid="staff-notifications-settings"
      onClick={()=>{setOpen(false);navigate('/workspace/profile');}}><Settings2 size={15}/></button>
   </div>
   <div className="staff-event-list">
    {visible.length?visible.slice(0,25).map(row=><button className={row.unread?'unread':''} key={row.id}
      type="button" disabled={busy} data-testid={'staff-notification-'+row.id}
      onClick={()=>void openEvent(row)}>
     <span className="staff-event-dot"/>
     <div><strong>{row.summary}</strong><small>{(row.category||row.kind).replaceAll('_',' ')} · {row.created_at?new Date(row.created_at).toLocaleString(greek?'el-CY':'en-GB'):''}</small></div>
     {row.unread&&<Check size={13}/>}
    </button>):<p>{greek?'Δεν υπάρχουν ειδοποιήσεις.':'No notifications to show.'}</p>}
   </div>
  </div>}
 </div>;
}
