import React,{useState} from 'react';
import {ArrowRight,Building2,CalendarClock,FileText,Search,ShieldCheck} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Empty,Modal,Notice,PageHeading} from '../components/Elements';
import {money} from '../components/customer360/FinancePanel';
import '../shop-workspace.css';
import '../sales-orders.css';

export default function SalesOrders(){
 const{language,error}=useApp();
 const[items,setItems]=useState<any[]>([]),[total,setTotal]=useState(0),[query,setQuery]=useState(''),[status,setStatus]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState<any>(null);
 const pageSize=25,t=(en:string,el:string)=>language==='el'?el:en;
 useResourceEffect(()=>{
  const params=new URLSearchParams({page:String(page),page_size:String(pageSize)});
  if(query.trim())params.set('q',query.trim());if(status)params.set('status',status);
  api('/sales/orders?'+params.toString()).then((result:any)=>{setItems(result.items||[]);setTotal(result.total||0);}).catch(error);
 },[query,status,page]);
 const openOrder=async(id:string)=>{try{setSelected(await api(`/sales/orders/${id}`));}catch(e){error(e);}};
 const pages=Math.max(1,Math.ceil(total/pageSize));
 return <div className="sales-workspace sales-orders" data-testid="sales-orders">
  <PageHeading title={t('Sales orders','Παραγγελίες πωλήσεων')} subtitle={t('Review customer-accepted direct Sales orders and their current tax, payment and fulfillment gates.','Ελέγξτε τις αποδεκτές παραγγελίες απευθείας πώλησης και τις φορολογικές, πληρωμής και εκτέλεσης.')}/>
  <Notice><span className="sales-order-gate-copy"><ShieldCheck size={16}/>{t('Accepted orders remain pending tax review. Payment, invoicing, financial posting, stock reservation and fulfillment are disabled until approved requirements are configured.','Οι αποδεκτές παραγγελίες εκκρεμούν φορολογικό έλεγχο. Η πληρωμή, τιμολόγηση, χρηματοοικονομική καταχώριση, δέσμευση αποθέματος και εκτέλεση παραμένουν ανενεργές μέχρι να ρυθμιστούν οι εγκεκριμένες απαιτήσεις.')}</span></Notice>
  <section className="sales-opportunity-section" data-testid="sales-order-list">
   <div className="c360-section-top"><div><h2>{t('Accepted orders','Αποδεκτές παραγγελίες')}</h2><p>{total} {t('orders','παραγγελίες')} · {t('Currencies are kept separate.','Τα νομίσματα παραμένουν ξεχωριστά.')}</p></div>
    <div className="sales-filter"><label className="sales-search"><Search size={16}/><input aria-label={t('Search sales orders','Αναζήτηση παραγγελιών')} placeholder={t('Order, company or quote reference','Παραγγελία, εταιρεία ή προσφορά')} value={query} onChange={e=>{setQuery(e.target.value);setPage(1);}} data-testid="sales-order-search"/></label><select aria-label={t('Filter order status','Φιλτράρισμα κατάστασης παραγγελίας')} value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}} data-testid="sales-order-status"><option value="">{t('All statuses','Όλες οι καταστάσεις')}</option><option value="pending_tax_review">{t('Pending tax review','Εκκρεμεί φορολογικός έλεγχος')}</option></select></div>
   </div>
   {items.length===0?<Empty title={t('No accepted orders yet','Δεν υπάρχουν ακόμη αποδεκτές παραγγελίες')} detail={t('Customer-accepted Sales quotes will appear here for the assigned Sales team.','Οι προσφορές που αποδέχονται οι πελάτες θα εμφανίζονται εδώ για την αρμόδια ομάδα πωλήσεων.')}/>:<div className="sales-opportunity-list">{items.map(order=><article className="sales-opportunity-card" key={order.id} data-testid={`sales-order-${order.id}`}>
    <div className="sales-opportunity-main"><div className="sales-opportunity-title"><span className="sales-company-icon"><FileText size={17}/></span><div><h3>{order.title}</h3><strong>{order.company_name}</strong></div></div>
     <div className="sales-opportunity-meta"><Badge value={order.status}/><span><ShieldCheck size={13}/>{t('VAT','ΦΠΑ')}: {order.tax_status}</span><span><CalendarClock size={13}/>{t('Accepted','Αποδοχή')} <DateText value={order.accepted_at||order.created_at}/></span><span>{t('Quote version','Έκδοση προσφοράς')} {order.source_quote_version}</span></div>
    </div><div className="sales-opportunity-value"><strong>{money(order.net_subtotal_minor,order.currency,language)}</strong><small>{t('Before VAT · payment not requested','Προ ΦΠΑ · δεν ζητήθηκε πληρωμή')}</small><Button variant="secondary small" onClick={()=>openOrder(order.id)} data-testid={`sales-order-open-${order.id}`}>{t('Review order','Έλεγχος παραγγελίας')}<ArrowRight size={14}/></Button></div>
   </article>)}</div>}
   {pages>1&&<div className="shop-pagination" data-testid="sales-order-pagination"><span>{t('Page','Σελίδα')} {page} / {pages}</span><Button variant="secondary small" disabled={page<=1} onClick={()=>setPage(v=>v-1)}>{t('Previous','Προηγούμενη')}</Button><Button variant="secondary small" disabled={page>=pages} onClick={()=>setPage(v=>v+1)}>{t('Next','Επόμενη')}</Button></div>}
  </section>
  {selected&&<Modal open onClose={()=>setSelected(null)} title={selected.title} description={t('Accepted direct Sales order','Αποδεκτή παραγγελία απευθείας πώλησης')}>
   <div className="sales-order-detail" data-testid="sales-order-detail"><div className="sales-detail-summary"><strong><Building2 size={15}/> {selected.company_name}</strong>{selected.contact_name&&<span>{selected.contact_name}</span>}{selected.customer_id&&<a href={`/workspace/customers/${selected.customer_id}`}>{t('Open Customer 360','Άνοιγμα Customer 360')}<ArrowRight size={14}/></a>}<div className="sales-order-state-grid"><div><small>{t('Order state','Κατάσταση')}</small><Badge value={selected.status}/></div><div><small>{t('Tax','Φόρος')}</small><strong>{selected.tax_status}</strong></div><div><small>{t('Payment','Πληρωμή')}</small><strong>{selected.payment_status}</strong></div><div><small>{t('Fulfillment','Εκτέλεση')}</small><strong>{selected.fulfillment_status}</strong></div></div>
    <p>{t('Accepted','Αποδοχή')}: <DateText value={selected.accepted_at}/></p><p>{t('Quote reference','Αναφορά προσφοράς')}: {selected.source_quote_id} · v{selected.source_quote_version}</p>{selected.source_quote_option_title&&<p><strong>{t('Selected package','Επιλεγμένο πακέτο')}:</strong> {selected.source_quote_option_title}</p>}<p>{t('Subtotal before VAT','Υποσύνολο προ ΦΠΑ')}: {money(selected.subtotal_minor,selected.currency,language)}{selected.discount_minor>0&&<> · {t('Discount','Έκπτωση')}: −{money(selected.discount_minor,selected.currency,language)}</>}<br/><strong>{t('Net before VAT','Καθαρό προ ΦΠΑ')}: {money(selected.net_subtotal_minor,selected.currency,language)}</strong></p></div>
    <h3>{t('Accepted products','Αποδεκτά προϊόντα')}</h3><div className="sales-quote-item-list">{selected.lines?.map((line:any,index:number)=><div key={index}><strong>{line.title}</strong><small>{line.sku} · {line.quantity} × {money(line.unit_price_minor,selected.currency,language)}</small><span>{money(line.subtotal_minor,selected.currency,language)}</span></div>)}</div>
    <section className="sales-quote-terms-view"><h3>{t('Commercial terms','Εμπορικοί όροι')}</h3><dl>{[['Payment',selected.commercial_terms?.payment_terms],['Delivery',selected.commercial_terms?.delivery_terms],['Warranty',selected.commercial_terms?.warranty_terms],['License',selected.commercial_terms?.license_terms]].filter(([,value])=>!!value).map(([label,value]:any)=><div key={label}><dt>{t(label,({Payment:'Πληρωμή',Delivery:'Παράδοση',Warranty:'Εγγύηση',License:'Άδεια'} as any)[label])}</dt><dd>{value}</dd></div>)}</dl></section>
    <Notice>{t('This view is read-only while tax treatment is pending. It does not issue an invoice, request payment or start fulfillment.','Η προβολή είναι μόνο για ανάγνωση όσο εκκρεμεί ο φορολογικός έλεγχος. Δεν εκδίδει τιμολόγιο, δεν ζητά πληρωμή και δεν ξεκινά την εκτέλεση.')}</Notice>
    <div className="form-actions"><Button variant="secondary" onClick={()=>setSelected(null)}>{t('Close','Κλείσιμο')}</Button></div>
   </div>
  </Modal>}
 </div>;
}
