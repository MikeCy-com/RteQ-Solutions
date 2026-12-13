import React,{useEffect,useState} from 'react';
import {Bell,CheckCheck} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import './StaffEventBell.css';

type PortalNotice={id:string;customer_id:string;kind:string;created_at?:string;
 title?:string;order_no?:string;ticket_no?:string;order_id?:string;ticket_id?:string;
 days_remaining?:number;license_domain?:string;license_id?:string;subject?:string;to_status?:string;shipment_status?:string;cart_item_count?:number;read_by?:string[]};

function destination(row:PortalNotice){
 if(row.kind==='support_ticket_reply')return '/portal/support/'+encodeURIComponent(row.ticket_id||'');
 if(['file_order_status','file_order_question'].includes(row.kind))
  return '/portal/files/'+encodeURIComponent(row.order_id||'');
 if(row.kind==='shop_shipment_update')
  return '/portal/shop/orders?order_id='+encodeURIComponent(row.order_id||'');
 if(row.kind==='license_expiry')return '/portal/tools';
 if(row.kind==='abandoned_cart')return '/portal/shop/cart';
 return '/portal';
}

export default function PortalNotificationBell(){
 const {user,language}=useApp(),el=language==='el',navigate=useNavigate();
 const [limit,setLimit]=useState(25);
 const labels:Record<string,string>=el?{
  file_order_status:'Κατάσταση παραγγελίας αρχείου',file_order_question:'Ερώτηση για παραγγελία αρχείου',
  support_ticket_reply:'Απάντηση υποστήριξης',shop_shipment_update:'Ενημέρωση αποστολής',license_expiry:'Λήξη άδειας',abandoned_cart:'Το καλάθι αγορών σας περιμένει'
 }:{
  file_order_status:'File order status',file_order_question:'File order question',
  support_ticket_reply:'Support reply',shop_shipment_update:'Shipment update',license_expiry:'Licence expiry',abandoned_cart:'Your shopping cart is waiting'
 };
 const[rows,setRows]=useState<PortalNotice[]>([]),[open,setOpen]=useState(false),[busy,setBusy]=useState(false);
 useEffect(()=>{
  let active=true,loading=false;setRows([]);setOpen(false);setLimit(25);
  const load=async()=>{
   if(loading)return;
   loading=true;
   try{const data=await api<PortalNotice[]>('/portal/notifications');if(active)setRows(data);}
   catch{/* Keep the existing read-only snapshot during temporary disconnection. */}
   finally{loading=false;}
  };
  void load();
  const interval=window.setInterval(()=>{if(document.visibilityState==='visible')void load();},30000);
  const visible=()=>{if(document.visibilityState==='visible')void load();};
  document.addEventListener('visibilitychange',visible);
  return()=>{active=false;window.clearInterval(interval);document.removeEventListener('visibilitychange',visible);};
 },[user.id]);
 const unread=rows.filter(row=>!row.read_by?.includes(user.id)).length;
 const markOne=async(row:PortalNotice)=>{
  if(busy)return;
  setBusy(true);
  try{
   await api('/customers/'+encodeURIComponent(row.customer_id)+'/360/notifications/'+encodeURIComponent(row.id)+'/read','POST');
   setRows(previous=>previous.map(item=>item.id===row.id?
    {...item,read_by:[...new Set([...(item.read_by||[]),user.id])]}:item));
   setOpen(false);
   if(row.kind==='license_expiry'){
    const tabs:Record<string,string>={entitlements:'support-licenses',update_licenses:'updates',subscriptions:'subscriptions'};
    navigate(destination(row),{state:{deviceAccount:row.customer_id,deviceTab:tabs[row.license_domain||'']}});
   }else navigate(destination(row));
  }catch{toast.error(el?'Η ειδοποίηση δεν είναι πλέον διαθέσιμη.':'Notification is no longer available.');}
  finally{setBusy(false);}
 };
 const markAll=async()=>{
  if(busy)return;
  setBusy(true);
  try{
   await api('/portal/notifications/read-all','POST');
   setRows(previous=>previous.map(item=>({...item,read_by:[...new Set([...(item.read_by||[]),user.id])]})));
  }catch{toast.error(el?'Δεν ήταν δυνατή η ενημέρωση των ειδοποιήσεων.':'Could not update your notifications.');}
  finally{setBusy(false);}
 };
 return <div className="staff-event-bell">
  <button type="button" className="staff-event-trigger" data-testid="portal-notification-bell"
    aria-label={el?'Ειδοποιήσεις πελάτη':'Your notifications'} aria-expanded={open} onClick={()=>setOpen(!open)}>
   <Bell size={18}/>{unread>0&&<span>{Math.min(unread,99)}</span>}
  </button>
  {open&&<div className="staff-event-dropdown" role="region" aria-label={el?'Ειδοποιήσεις πελάτη':'Your notifications'}>
   <header><strong>{el?'Ειδοποιήσεις':'Notifications'}</strong>
    <button type="button" aria-label={el?'Κλείσιμο':'Close'} onClick={()=>setOpen(false)}>×</button></header>
   <div className="staff-event-actions">
    <span>{el?'Μη αναγνωσμένες':'Unread'}: {unread}</span>
    <button type="button" data-testid="portal-notifications-read-all" disabled={!unread||busy} onClick={()=>void markAll()}>
     <CheckCheck size={14}/>{el?'Όλα διαβάστηκαν':'Mark all read'}
    </button>
   </div>
   <div className="staff-event-list">
    {rows.length?rows.slice(0,limit).map(row=><button type="button" key={row.id} disabled={busy}
      data-testid={'portal-notification-'+row.id}
      className={!row.read_by?.includes(user.id)?'unread':''} onClick={()=>void markOne(row)}>
     <span className="staff-event-dot"/>
     <div><strong>{row.order_no||row.ticket_no||row.title||labels[row.kind]}</strong>
      <small>{(row.order_no||row.ticket_no||row.title)?labels[row.kind]:null}
       {row.to_status?' · '+row.to_status.replaceAll('_',' '):''}
       {row.kind==='abandoned_cart'&&typeof row.cart_item_count==='number'?' · '+row.cart_item_count+' '+(el?'προϊόντα':'items'):''}
       {row.kind==='license_expiry'&&typeof row.days_remaining==='number'&&
        (' · '+new Intl.RelativeTimeFormat(el?'el':'en',{numeric:'auto'}).format(row.days_remaining,'day'))}
       {row.created_at?' · '+new Date(row.created_at).toLocaleString(el?'el-CY':'en-GB'):''}</small></div>
    </button>):<p>{el?'Δεν υπάρχουν ειδοποιήσεις.':'No notifications yet.'}</p>}
    {rows.length>limit&&<button type="button" data-testid="more-notices" onClick={()=>setLimit(n=>n+25)}>{el?'Περισσότερες ειδοποιήσεις':'Show more notifications'}</button>}
   </div>
  </div>}
 </div>;
}
