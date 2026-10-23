import React,{useState} from 'react';
import {ArrowUpRight,Bell,Check} from 'lucide-react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,DateText} from './Elements';
import {fileOrderStatusLabel} from '../file-order-notifications';

export default function FileOrderNotifications(){
 const{language,user,error}=useApp();
 const[rows,setRows]=useState<any[]>([]);
 const load=()=>api('/portal/notifications').then(setRows).catch(error);
 useResourceEffect(()=>{load();},[user.id]);
 const notices=rows.filter(row=>row.kind==='file_order_status'||row.kind==='file_order_question'||row.kind==='shop_shipment_update');
 return <section className="activity-section operations-panel" data-testid="portal-file-notifications">
  <div className="section-header"><h2><Bell size={17}/>{language==='el'?'Ενημερώσεις παραγγελιών':'Order updates'}<span>{notices.filter(row=>!row.read_by?.includes(user.id)).length}</span></h2></div>
  {notices.length? <div className="operations-row-list">{notices.map(row=><article className="file-order-notice" key={row.id} data-testid={`file-order-notification-${row.id}`}>
    <span><strong>{row.order_no||row.title}</strong><small>{row.kind==='file_order_question'?(language==='el'?'Απαιτείται η απάντησή σας':'Your reply is needed'):row.kind==='shop_shipment_update'?`${language==='el'?'Αποστολή':'Shipment'} · ${(row.shipment_status||'').replaceAll('_',' ')}${row.carrier?` · ${row.carrier}`:''}${row.tracking_number?` · ${row.tracking_number}`:''}`:fileOrderStatusLabel(row.to_status,language)} · <DateText value={row.created_at}/></small>{row.customer_message&&<small>{row.customer_message}</small>}</span>
    <Link to={row.kind==='shop_shipment_update'?`/portal/shop/orders?order_id=${encodeURIComponent(row.order_id)}`:`/portal/files/${encodeURIComponent(row.order_id)}`} aria-label={language==='el'?'Άνοιγμα παραγγελίας':'Open order'}><ArrowUpRight size={15}/></Link>
    {!row.read_by?.includes(user.id)&&<Button variant="secondary small" data-testid={`read-file-order-notification-${row.id}`} onClick={()=>api(`/customers/${encodeURIComponent(row.customer_id)}/360/notifications/${encodeURIComponent(row.id)}/read`,'POST').then(load).catch(error)}><Check size={14}/>{language==='el'?'Διαβάστηκε':'Mark read'}</Button>}
   </article>)}</div>:<p className="operations-note">{language==='el'?'Δεν υπάρχουν ενημερώσεις παραγγελιών.':'No order updates yet.'}</p>}
 </section>;
}

