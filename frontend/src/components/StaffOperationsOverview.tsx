import React from 'react';
import {Link} from 'react-router-dom';
import {AlertCircle,ArrowUpRight,CalendarDays,CheckCircle2,Clock3,FileText,
 Headphones,MessageCircle,Monitor,RefreshCw,Users,Wallet,Inbox,ShoppingBag,UserCheck,
 Wrench,Mail} from 'lucide-react';
import StaffNoteNotifications from './StaffNoteNotifications';
import StaffSupportNotifications from './StaffSupportNotifications';
import '../staff-operations-overview.css';

export type AwayBriefing={
 has_previous_visit:boolean;since:string|null;checked_at:string;
 support_new_open:number|null;files_new_open:number|null;
 revisions_new_open:number|null;website_unread_new:number|null;
 registrations_new_pending?:number|null;shop_orders_new_ready?:number|null
};
type Props={
 d:any;language:string;user:any;heroImage?:string;updatedAt:string;stale:boolean;
 briefing:AwayBriefing|null;briefingUnavailable:boolean;
 chats:any[]|null;chatsUnavailable:boolean;
 has:(permission:string)=>boolean;onSchedule:()=>void
};
type Row={id:string;type:string;title:string;detail:string;date:string;path:string;priority?:boolean};
const dateText=(value:string,language:string)=>{
 const d=new Date(value);
 return Number.isNaN(d.getTime())?'—':d.toLocaleString(language==='el'?'el-CY':'en-GB',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
};
const iconFor=(kind:string)=>{
 if(kind==='registration')return UserCheck;
 if(kind==='shop')return ShoppingBag;
 if(kind==='website')return Mail;
 if(kind==='live')return MessageCircle;
 if(kind==='messages')return Inbox;
 if(kind==='support')return Headphones;
 if(kind==='files')return FileText;
 if(kind==='remote')return Monitor;
 return Clock3;
};

export default function StaffOperationsOverview({
 d,language,user,heroImage,updatedAt,stale,briefing,briefingUnavailable,chats,chatsUnavailable,
 has,onSchedule
}:Props){
 const [showAdditional,setShowAdditional]=React.useState(false);
 const el=language==='el';
 const tr=(en:string,greek:string)=>el?greek:en;
 const current=!!d;
 const time=updatedAt?dateText(updatedAt,language):'';
 const name=String(user?.name||'').trim().split(/\s+/)[0]||'RTEQ';
 const livePermission=has('message.read')||
  (user?.roles?.some((role:string)=>['sales_rep','sales_manager'].includes(role))&&has('sales.view'));
 const openLive=(chatsUnavailable?[]:chats||[]).filter((c:any)=>c.unread&&c.status!=='closed');
 const availableCount=(value:any,known=true)=>known&&typeof value==='number'?value:'—';
 const reviewer=user?.roles?.some((r:string)=>['admin','super_admin'].includes(r))&&
  has('customer.write')&&has('customer.settings.write')&&has('customer.read');
 const cards=[
  {id:'registration',label:tr('Registrations to approve','Εγγραφές προς έγκριση'),
   detail:tr('New accounts and existing CRM matches','Νέοι λογαριασμοί και αντιστοιχίσεις CRM'),value:availableCount(d?.pending_registrations,current),
   path:'/workspace/registrations',show:!!reviewer},
  {id:'shop',label:tr('Paid orders to prepare','Πληρωμένες παραγγελίες'),
   detail:tr('Prepare and dispatch','Προετοιμασία και αποστολή'),value:availableCount(d?.shop_orders_ready,current),
   path:'/workspace/shop/orders?payment_status=paid&provider_verified=true',show:has('shop.orders.view')},
  {id:'website',label:tr('Website enquiries','Μηνύματα ιστοσελίδας'),detail:tr('Awaiting review','Χωρίς έλεγχο'),
   value:availableCount(d?.website_enquiries_unread,current),path:'/workspace/messages?tab=website',
   show:has('message.read')},
  {id:'live',label:tr('Website live chats','Ζωντανές συνομιλίες'),detail:tr('Unread recent chats','Αδιάβαστες πρόσφατες συνομιλίες'),
   value:availableCount(openLive.length,!!chats&&!chatsUnavailable),path:'/workspace/messages?tab=live',show:!!livePermission},
  {id:'messages',label:tr('Customer messages','Μηνύματα πελατών'),detail:tr('Unread conversations','Αδιάβαστες συνομιλίες'),
   value:availableCount(d?.messages,current),path:'/workspace/messages',show:has('message.read')},
  {id:'support',label:tr('Support requests','Αιτήματα υποστήριξης'),detail:tr('Currently open','Ανοιχτά αιτήματα'),
   value:availableCount(d?.tickets,current),path:'/workspace/support',show:has('support.read')},
  {id:'files',label:tr('File requests','Αιτήματα αρχείων'),detail:tr('Still in progress','Σε εξέλιξη'),
   value:availableCount(d?.file_orders,current),path:'/workspace/files',show:has('file.read')},
  {id:'remote',label:tr('Remote sessions','Απομακρυσμένες εργασίες'),detail:tr('Waiting or active','Σε αναμονή / ενεργές'),
   value:availableCount(d?.remote_requests_count,current),path:'/workspace/remote',show:has('remote.read')},
 ].filter(item=>item.show);
 const away=[
  {id:'registration',value:briefing?.registrations_new_pending,path:'/workspace/registrations',
   label:tr('New registrations pending approval','Νέες εγγραφές προς έγκριση')},
  {id:'shop',value:briefing?.shop_orders_new_ready,path:'/workspace/shop/orders?payment_status=paid&provider_verified=true',
   label:tr('New paid orders to prepare','Νέες πληρωμένες παραγγελίες')},
  {id:'support',value:briefing?.support_new_open,path:'/workspace/support',
   label:tr('New open support requests','Νέα ανοιχτά αιτήματα υποστήριξης')},
  {id:'files',value:briefing?.files_new_open,path:'/workspace/files',
   label:tr('New open file requests','Νέα ανοιχτά αιτήματα αρχείων')},
  {id:'revisions',value:briefing?.revisions_new_open,path:'/workspace/files',
   label:tr('Revisions needing work','Διορθώσεις που χρειάζονται ενέργεια')},
  {id:'website',value:briefing?.website_unread_new,path:'/workspace/messages?tab=website',
   label:tr('New unread website enquiries','Νέα αδιάβαστα μηνύματα ιστοσελίδας')},
 ].filter(item=>typeof item.value==='number');
 const rows:Row[]=[];
 if(reviewer)for(const x of d?.recent_registrations||[])rows.push({
   id:'registration-'+x.id,type:'registration',
   title:x.business_name||x.name||tr('New registration','Νέα εγγραφή'),
   detail:x.match_request
    ?(x.email_verified?tr('Existing CRM match · verify identity','Αντιστοίχιση CRM · έλεγχος ταυτότητας'):
      tr('Existing CRM match · email verification pending','Αντιστοίχιση CRM · αναμονή email'))
    :tr('Approval required','Αναμονή έγκρισης')+' · '+(x.customer_type||''),
   date:x.created_at,
   path:x.match_request?'/workspace/registrations?matches=1&match='+encodeURIComponent(x.id):
    '/workspace/registrations?review='+encodeURIComponent(x.id),priority:true
 });
 if(has('shop.orders.view'))for(const x of d?.recent_shop_orders||[])rows.push({
   id:'shop-'+x.id,type:'shop',
   title:x.order_no||tr('Paid shop order','Πληρωμένη παραγγελία'),
   detail:x.shipping_address_verified===false?
    tr('Check delivery address before dispatch','Έλεγχος διεύθυνσης αποστολής'):
    tr('Prepare items for dispatch','Προετοιμασία για αποστολή'),
   date:x.verified_at||x.created_at,
   path:'/workspace/shop/orders?order='+encodeURIComponent(x.id),priority:true
 });
 if(has('message.read')){
  for(const x of d?.website_enquiries||[])rows.push({id:'website-'+x.id,type:'website',
   title:x.subject||tr('Website enquiry','Μήνυμα ιστοσελίδας'),
   detail:x.name||tr('Website visitor','Επισκέπτης'),date:x.created_at,
   path:'/workspace/messages?tab=website&enquiry='+encodeURIComponent(x.id),priority:true});
  for(const x of d?.unread_conversations||[])rows.push({id:'message-'+x.id,type:'messages',
   title:x.subject||tr('Customer message','Μήνυμα πελάτη'),
   detail:x.customer_name||tr('Customer','Πελάτης'),date:x.last_message_at||x.created_at,
   path:'/workspace/messages?conversation='+encodeURIComponent(x.id),priority:true});
 }
 if(livePermission)for(const x of openLive.slice(0,6))rows.push({
   id:'chat-'+x.id,type:'live',title:x.subject||tr('Website chat','Συνομιλία ιστοσελίδας'),
   detail:x.name||tr('Website visitor','Επισκέπτης'),date:x.last_message_at||x.updated_at||x.created_at,
   path:'/workspace/messages?tab=live&chat='+encodeURIComponent(x.id),priority:true});
 if(has('support.read'))for(const x of d?.recent_tickets||[])rows.push({
   id:'ticket-'+x.id,type:'support',title:x.subject||x.ticket_no||tr('Support request','Αίτημα υποστήριξης'),
   detail:x.ticket_no||tr('Support ticket','Αίτημα'),date:x.updated_at||x.created_at,
   path:'/workspace/support/'+encodeURIComponent(x.id),priority:x.priority==='urgent'});
 if(has('file.read'))for(const x of d?.recent_orders||[])rows.push({
   id:'file-'+x.id,type:'files',title:x.order_no||tr('File service request','Αίτημα αρχείου'),
   detail:x.vehicle||tr('Technical file order','Τεχνικό αρχείο'),date:x.updated_at||x.submitted_at||x.created_at,
   path:'/workspace/files/'+encodeURIComponent(x.id),
   priority:x.status==='revision_requested'||x.status==='on_hold'});
 if(has('remote.read'))for(const x of d?.remote_requests||[])rows.push({
   id:'remote-'+x.id,type:'remote',title:x.device_name||tr('Remote service','Απομακρυσμένη υπηρεσία'),
   detail:x.customer_name||tr('Remote request','Αίτημα'),date:x.created_at,
   path:'/workspace/remote'});
 const recent=rows.filter(r=>r.date&&!Number.isNaN(Date.parse(r.date)))
  .sort((a,b)=>Date.parse(b.date)-Date.parse(a.date)).slice(0,7);
 const shortcuts=[
  {id:'registrations',label:tr('Registration approvals','Εγκρίσεις εγγραφών'),
   path:'/workspace/registrations',icon:UserCheck,show:!!reviewer},
  {id:'shop-orders',label:tr('Shop orders','Παραγγελίες καταστήματος'),
   path:'/workspace/shop/orders',icon:ShoppingBag,show:has('shop.orders.view')},
  {id:'customers',label:tr('Customers','Πελάτες'),path:'/workspace/customers',icon:Users,show:has('customer.read')},
  {id:'files',label:tr('File Services','Υπηρεσίες Αρχείων'),path:'/workspace/files',icon:FileText,show:has('file.read')},
  {id:'support',label:tr('Support','Υποστήριξη'),path:'/workspace/support',icon:Headphones,show:has('support.read')},
  {id:'messages',label:tr('Inbox','Εισερχόμενα'),path:'/workspace/messages',icon:Inbox,show:has('message.read')||!!livePermission},
  {id:'appointments',label:tr('Appointments','Ραντεβού'),path:'/workspace/appointments',icon:CalendarDays,show:has('support.read')},
  {id:'remote',label:tr('Remote Services','Απομακρυσμένες υπηρεσίες'),path:'/workspace/remote',icon:Monitor,show:has('remote.read')},
  {id:'licenses',label:tr('Licences','Άδειες'),path:'/workspace/customers?license_expiry_days=30',icon:Wrench,
   show:has('licenses.read')&&has('customer.read')},
  {id:'shop',label:tr('Shop','Κατάστημα'),path:'/workspace/shop',icon:Wallet,
   show:has('shop.view')||has('shop.orders.view')||has('shop.products.view')||has('catalog.read')},
 ].filter(item=>item.show);
 const pulse=[
  {id:'customers',label:tr('Active customers','Ενεργοί πελάτες'),value:d?.customers,show:has('customer.read')},
  {id:'new',label:tr('New customers · 7 days','Νέοι πελάτες · 7 ημέρες'),value:d?.new_customers_count,show:has('customer.read')},
  {id:'expiring',label:tr('Licences expiring · 30 days','Άδειες που λήγουν · 30 ημέρες'),
   value:d?.license_expiry_counts?.['30_days'],show:has('licenses.read')},
  {id:'appointments',label:tr('Appointments today','Σημερινά ραντεβού'),value:d?.appointments_today,show:has('support.read')},
  {id:'overdue',label:tr('Overdue invoices','Ληξιπρόθεσμα τιμολόγια'),
   value:d?.finance_exceptions?.overdue_invoices,show:has('finance.read')},
 ].filter(item=>item.show);
 return <div className="staff-operations-overview" data-testid="staff-operations-overview">
  <section className="workspace-banner staff-overview-banner" style={heroImage?{backgroundImage:`url(${heroImage})`}:undefined}>
   <div className="banner-shade"/>
   <div><span className="eyebrow">{new Date().toLocaleDateString(el?'el-CY':'en-GB',{
    weekday:'long',day:'numeric',month:'long',year:'numeric'})}</span>
    <h1 data-testid="dashboard-greeting">{tr('Welcome back','Καλώς ήρθες ξανά')}, {name}.</h1>
    <p>{tr('Your operations at a glance.','Όλη η εικόνα των εργασιών σου, με μια ματιά.')}</p>
   </div><div className="banner-mark" aria-hidden="true">RTEQ<span>OS</span></div>
  </section>
  {stale&&<div role="alert" className="staff-overview-warning" data-testid="dashboard-stale">
   <AlertCircle size={17}/>{tr('Live update failed. Showing the last received snapshot; counts may have changed.',
    'Απέτυχε η ενημέρωση. Προβάλλεται η τελευταία εικόνα· οι αριθμοί ίσως έχουν αλλάξει.')}</div>}
  <div className="staff-overview-heading"><div><h2>{tr('Needs attention','Χρειάζονται προσοχή')}</h2>
   <p>{tr('Open requests and unread messages across your permitted work areas.',
    'Ανοιχτά αιτήματα και αδιάβαστα μηνύματα στις εργασίες που διαχειρίζεσαι.')}</p></div>
   <span className="staff-overview-sync" data-testid="operations-updated-at"><RefreshCw size={13}/>
    {time?tr('Updated','Ενημερώθηκε')+' '+time:tr('Loading','Φόρτωση')+'…'}</span>
  </div>
  {!current&&<p role="status" className="staff-overview-loading">{tr(
    'Checking your work queues…','Έλεγχος εκκρεμοτήτων…')}</p>}
  <div className="staff-overview-kpis" data-testid="dashboard-attention-kpis">{cards.map(item=>{
   const Icon=iconFor(item.id);
   return <Link to={item.path} key={item.id} data-testid={`dashboard-attention-${item.id}`}
    className={'staff-overview-kpi'+(typeof item.value==='number'&&item.value>0?' has-work':'')}>
    <span className="staff-overview-kpi-icon"><Icon size={18}/></span>
    <span className="staff-overview-kpi-value">{item.value}</span>
    <strong>{item.label}</strong><small>{item.detail}</small>
    <ArrowUpRight size={15} className="staff-overview-kpi-arrow" aria-hidden="true"/>
   </Link>;
  })}</div>
  <section className="staff-overview-away" data-testid="dashboard-away-summary">
   <div className="staff-overview-section-heading"><div><h2>{tr('Since your last visit','Από την τελευταία επίσκεψη')}</h2>
    {briefing?.has_previous_visit&&briefing.since&&<p>{tr('New requests still requiring work since','Νέες εκκρεμότητες από')} {dateText(briefing.since,language)}</p>}
   </div><Clock3 size={18} aria-hidden="true"/></div>
   {briefingUnavailable?<p role="status" data-testid="dashboard-away-unavailable">{tr(
    'Previous visit activity could not be verified. Current work queues are still available above.',
    'Δεν επιβεβαιώθηκε το ιστορικό επίσκεψης. Οι τρέχουσες εκκρεμότητες εμφανίζονται πιο πάνω.')}</p>:
    briefing?.has_previous_visit?<div className="staff-overview-away-grid">{away.length?away.map(item=>
     <Link to={item.path} key={item.id} data-testid={`dashboard-away-${item.id}`}>
      <strong>{item.value}</strong><span>{item.label}</span><ArrowUpRight size={14}/></Link>):
     <p>{tr('No permitted event categories are available.','Δεν υπάρχουν διαθέσιμες κατηγορίες συμβάντων.')}</p>}</div>:
    <p data-testid="dashboard-away-first">{briefing?
     tr('Visit tracking starts today. The open items above are live workload totals.',
        'Η καταγραφή επισκέψεων αρχίζει σήμερα. Οι πιο πάνω αριθμοί δείχνουν τις τρέχουσες εκκρεμότητες.'):
     tr('Checking previous dashboard activity…','Έλεγχος προηγούμενης δραστηριότητας…')}</p>}
  </section>
  <div className="staff-overview-main">
   <section className="staff-overview-feed" data-testid="dashboard-priority-feed">
    <div className="staff-overview-section-heading"><div><h2>{tr('Latest items requiring attention','Πρόσφατες εκκρεμότητες')}</h2>
     <p>{tr('Open the related workspace to take action.','Άνοιξε την αντίστοιχη περιοχή για ενέργεια.')}</p></div></div>
    {recent.length?<div className="staff-overview-feed-list">{recent.map(row=>{
     const Icon=iconFor(row.type);
     return <Link key={row.id} data-testid={`dashboard-recent-${row.id}`} to={row.path}>
      <span className="staff-overview-feed-icon"><Icon size={17}/></span>
      <span className="staff-overview-feed-copy"><strong>{row.title}</strong>
       <small>{row.detail} · {dateText(row.date,language)}</small></span>
      <span className={'staff-overview-feed-type'+(row.priority?' priority':'')}>
       {({registration:tr('Registration','Εγγραφή'),shop:tr('Shop order','Παραγγελία'),website:tr('Website','Ιστοσελίδα'),live:tr('Live chat','Συνομιλία'),
         messages:tr('Message','Μήνυμα'),support:tr('Support','Υποστήριξη'),
         files:tr('File','Αρχείο'),remote:tr('Remote','Απομακρυσμένο')} as any)[row.type]}</span>
      <ArrowUpRight size={15}/></Link>;
    })}</div>:<div className="staff-overview-empty"><CheckCircle2 size={28}/>
     <strong>{current?tr('No recent pending items in this feed','Δεν υπάρχουν πρόσφατες εκκρεμότητες'):
      tr('Checking recent items…','Έλεγχος πρόσφατων εκκρεμοτήτων…')}</strong>
     {current&&<small>{tr('Use the totals above for complete open queues.','Δείτε τους αριθμούς πιο πάνω για όλες τις εκκρεμότητες.')}</small>}</div>}
    {chatsUnavailable&&livePermission&&<p role="status" className="staff-overview-inline-warning" data-testid="dashboard-chats-unavailable">
     {tr('Website chat status could not be checked. Open the inbox to verify.',
      'Δεν επιβεβαιώθηκε η κατάσταση συνομιλιών. Ελέγξτε τα εισερχόμενα.')}</p>}
   </section>
   <aside className="staff-overview-shortcuts" data-testid="dashboard-quick-access">
    <div className="staff-overview-section-heading"><h2>{tr('Quick access','Γρήγορη πρόσβαση')}</h2></div>
    <div className="staff-overview-shortcut-grid">{shortcuts.map(row=>{
     const Icon=row.icon;return <Link to={row.path} key={row.id} data-testid={`dashboard-quick-${row.id}`}>
      <Icon size={17}/><span>{row.label}</span><ArrowUpRight size={13}/></Link>;
    })}</div>
    {has('support.write')&&<button type="button" onClick={onSchedule}
     data-testid="schedule-appointment" className="staff-overview-schedule">
      <CalendarDays size={17}/>{tr('Schedule an appointment','Προγραμματισμός ραντεβού')}
      <ArrowUpRight size={14}/></button>}
   </aside>
  </div>
  {!!pulse.length&&<section className="staff-overview-pulse" data-testid="dashboard-business-pulse">
   <div className="staff-overview-section-heading"><h2>{tr('Business at a glance','Η επιχείρηση με μια ματιά')}</h2></div>
   <div>{pulse.map(item=><div key={item.id} data-testid={`dashboard-pulse-${item.id}`}>
    <strong>{availableCount(item.value,current)}</strong><span>{item.label}</span>
   </div>)}</div>
  </section>}
  {(has('customer.notes.read')||has('support.read'))&&<details className="staff-overview-notifications" onToggle={e=>setShowAdditional(e.currentTarget.open)}>
   <summary>{tr('Additional staff notifications','Πρόσθετες ειδοποιήσεις προσωπικού')}</summary>
   {showAdditional&&has('customer.notes.read')&&<StaffNoteNotifications/>}
   {showAdditional&&has('support.read')&&<StaffSupportNotifications/>}
  </details>}
 </div>;
}
