import {useEditConfirmation} from '../components/EditConfirmation';
import React,{useEffect,useState} from 'react';
import {NavLink,Link,useParams,useNavigate,useSearchParams} from 'react-router-dom';
import {ShoppingBag,ArrowRight,Save,ChevronUp,ChevronDown,LayoutDashboard,Package,Tags,Layers,Bookmark,ListChecks,KeyRound,Coins,Percent,Boxes,Truck,ClipboardList,RotateCcw,ChartBar,Settings} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Field,Badge,DateText,Modal} from '../components/Elements';
import {ProductsPanel} from '../components/shop/ProductsPanel';
import SpecificationsPanel from '../components/shop/SpecificationsPanel';
import {DirectoriesPanel} from '../components/shop/DirectoriesPanel';
import {PricingPanel} from '../components/shop/PricingPanel';
import {PromotionsPanel} from '../components/shop/PromotionsPanel';
import {InventoryPanel} from '../components/shop/InventoryPanel';
import SuppliersPanel from '../components/shop/SuppliersPanel';
import {LicensesPanel} from '../components/shop/LicensesPanel';
import ReturnsPanel from '../components/shop/ReturnsPanel';
import ShippingMethodsPanel from '../components/shop/ShippingMethodsPanel';
import ShipmentPanel from '../components/shop/ShipmentPanel';
import {OrderProgress,ActivationFilter} from '../components/shop/OrderProgress';
import OrderToolRegistration from '../components/shop/OrderToolRegistration';
import OrderLicencePanel from '../components/shop/OrderLicencePanel';
import OrderRefundPanel from '../components/shop/OrderRefundPanel';
import {shopLabel} from '../components/shop/ShopLabels';
import {money} from '../components/customer360/FinancePanel';
import '../customer360.css';
import '../shop-workspace.css';

const sections=[['dashboard','shop.view'],['products','shop.products.view'],['categories','shop.products.view'],['collections','shop.products.view'],['brands','shop.products.view'],['specifications','shop.products.view'],['licenses','shop.licenses.view'],['pricing','shop.pricing.view'],['promotions','shop.promotions.manage'],['inventory','shop.inventory.view'],['suppliers','shop.suppliers.view'],['orders','shop.orders.view'],['returns','shop.returns.view'],['reports','shop.reports.view'],['settings','shop.settings.manage']];
const shopNavGroups=[
 {title:{en:'Overview',el:'Επισκόπηση'},items:['dashboard','reports']},
 {title:{en:'Catalogue',el:'Κατάλογος'},items:['products','categories','collections','brands','specifications','licenses']},
 {title:{en:'Commercial',el:'Εμπορική διαχείριση'},items:['pricing','promotions','inventory','suppliers']},
 {title:{en:'Operations',el:'Λειτουργίες'},items:['orders','returns','settings']},
];
const shopNavIcons:Record<string,typeof ShoppingBag>={dashboard:LayoutDashboard,reports:ChartBar,products:Package,categories:Tags,collections:Layers,brands:Bookmark,specifications:ListChecks,licenses:KeyRound,pricing:Coins,promotions:Percent,inventory:Boxes,suppliers:Truck,orders:ClipboardList,returns:RotateCcw,settings:Settings};
const FulfilmentBadge=({value,language}:{value:string;language:string})=><span className={`badge status-${value}`}><span/>{value==='pending'?(language==='el'?'Σε αναμονή εκτέλεσης':'Pending fulfilment'):shopLabel(value,language)}</span>;
export default function ShopWorkspace(){
 const [routeParams]=useSearchParams();
 const{section='dashboard'}=useParams();const{language,user}=useApp();const navigate=useNavigate();const L=(k:string)=>shopLabel(k,language);const allowed=sections.filter(([,p])=>user.permissions.includes(p));
 if(!allowed.some(([s])=>s===section))return <p data-testid="shop-access-denied">{language==='el'?'Δεν έχετε πρόσβαση σε αυτή την ενότητα.':'You do not have access to this section.'}</p>;
 return <div className="shop-workspace" data-testid="shop-workspace"><PageHeading title={language==='el'?'Κατάστημα':'Shop'} subtitle="RTEQ AUTOMOTIVE SOLUTIONS" action={<a className="btn secondary" data-testid="shop-view-storefront" href="/shop" target="_blank" rel="noreferrer">{language==='el'?'Κατάστημα πελατών':'Storefront'}<ArrowRight size={15}/></a>}/><div className="shop-layout"><nav className="shop-nav" aria-label={language==='el'?'Διαχείριση καταστήματος':'Shop administration'}>{shopNavGroups.map(group=>{const items=group.items.filter(s=>allowed.some(([key])=>key===s));return items.length?<div className="shop-nav-group" key={group.title.en}><span className="shop-nav-title">{language==='el'?group.title.el:group.title.en}</span>{items.map(s=>{const Icon=shopNavIcons[s]||ShoppingBag;return <NavLink key={s} data-testid={`shop-nav-${s}`} to={'/workspace/shop/'+s} className={section===s?'active':''} end><Icon size={16} aria-hidden="true"/>{L(s)}</NavLink>;})}</div>:null;})}</nav><select className="shop-mobile-nav" aria-label={language==='el'?'Ενότητα καταστήματος':'Shop section'} data-testid="shop-section-select" value={section} onChange={e=>navigate('/workspace/shop/'+e.target.value)}>{shopNavGroups.map(group=>{const items=group.items.filter(s=>allowed.some(([key])=>key===s));return items.length?<optgroup key={group.title.en} label={language==='el'?group.title.el:group.title.en}>{items.map(s=><option key={s} value={s}>{L(s)}</option>)}</optgroup>:null;})}</select><main className="shop-content">
 {['dashboard','reports'].includes(section)&&<ShopDashboard report={section==='reports'}/>}{section==='products'&&<ProductsPanel key={routeParams.get('q')||''}/>}{section==='specifications'&&<SpecificationsPanel/>}{['categories','collections','brands'].includes(section)&&<DirectoriesPanel kind={section}/>} {section==='licenses'&&<LicensesPanel key={routeParams.get('q')||''}/>}{section==='pricing'&&<PricingPanel/>}{section==='promotions'&&<PromotionsPanel/>}{section==='inventory'&&<InventoryPanel/>}{section==='suppliers'&&<SuppliersPanel/>}{section==='orders'&&<ShopOrders/>}{section==='returns'&&<ReturnsPanel/>}{section==='settings'&&<ShopSettings/>}
 </main></div></div>;
}

const TaxonomySales=({dimension,rows,period,language,canSeeAmounts}:{dimension:'category'|'brand';rows:any[];period:{start:string;end:string};language:string;canSeeAmounts:boolean})=>{
 const isCategory=dimension==='category',heading=isCategory?(language==='el'?'Πωλήσεις ανά κατηγορία':'Sales by category'):(language==='el'?'Πωλήσεις ανά μάρκα':'Sales by brand');
 const drilldown=(item:any)=>{const filters=new URLSearchParams({payment_status:'paid',provider_verified:'true',start_date:period.start,end_date:period.end});const key=isCategory?(item.taxonomy_id?'category_id':'category_unassigned'):(item.taxonomy_id?'brand_id':'brand_unassigned');filters.set(key,item.taxonomy_id||'true');return `/workspace/shop/orders?${filters}`;};
 return <section className="shop-best-sellers" data-testid={`shop-sales-by-${dimension}`}><div><h3>{heading}</h3><p>{language==='el'?'Ποσότητες από επιβεβαιωμένες πληρωμένες παραγγελίες. Τα νομίσματα εμφανίζονται χωριστά.':'Units from provider-verified paid orders. Currencies are shown separately.'}</p></div>{rows?.length?<div className="table-wrap"><table><thead><tr><th>{isCategory?(language==='el'?'Κατηγορία':'Category'):(language==='el'?'Μάρκα':'Brand')}</th><th>{language==='el'?'Νόμισμα':'Currency'}</th><th>{language==='el'?'Τεμάχια':'Units'}</th>{canSeeAmounts&&<th>{language==='el'?'Μικτή αξία εμπορευμάτων':'Gross merchandise'}</th>}</tr></thead><tbody>{rows.map((item:any,index:number)=><tr key={`${item.taxonomy_id||'unassigned'}:${item.currency}`} data-testid={`shop-sales-${dimension}-${index}`}><td><Link to={drilldown(item)}>{item.title?.[language]||item.title?.en||(isCategory?(language==='el'?'Χωρίς κατηγορία':'Unassigned category'):(language==='el'?'Χωρίς μάρκα':'Unassigned brand'))}</Link></td><td>{item.currency}</td><td>{item.units_sold}</td>{canSeeAmounts&&<td>{typeof item.gross_merchandise_minor==='number'?money(item.gross_merchandise_minor,item.currency,language):'—'}</td>}</tr>)}</tbody></table></div>:<p className="c360-empty">{language==='el'?'Δεν υπάρχουν πληρωμένες παραγγελίες για το διάστημα.':'No paid orders in this period.'}</p>}</section>;
};

const ShopDashboard=({report}:{report:boolean})=>{
 const{language,error,user}=useApp();
 const L=(k:string)=>shopLabel(k,language);
 const[d,setD]=useState<any>(null),[dates,setDates]=useState({start:'',end:''});
 useResourceEffect(()=>{api('/shop/management/dashboard?'+new URLSearchParams(Object.entries(dates).filter(([,v])=>v))).then(setD).catch(error);},[dates]);
 const bestSellerOrders=(item:any)=>`/workspace/shop/orders?${new URLSearchParams({payment_status:'paid',provider_verified:'true',product_id:item.product_id,start_date:d.period.start,end_date:d.period.end})}`;
 return (
  <section>
   <div className="c360-section-top"><h2>{L(report?'reports':'dashboard')}</h2><div className="shop-date-filter"><input data-testid="shop-period-start" type="date" aria-label="Period start" value={dates.start} onChange={e=>setDates({...dates,start:e.target.value})}/><span>—</span><input data-testid="shop-period-end" type="date" aria-label="Period end" value={dates.end} onChange={e=>setDates({...dates,end:e.target.value})}/></div></div>
   <p className="c360-gate" data-testid="shop-commerce-gate">{L('gate')}</p>
   {d&&(
    <>
     <div className="shop-kpis">{Object.entries(d.products).map(([key,value]:any)=><Link key={key} data-testid={`shop-product-kpi-${key}`} to={'/workspace/shop/products?'+(key==='unclassified'?'type=unclassified':'status='+key)}><span>{L('products')} · {L(key)}</span><strong>{value}</strong><ArrowRight size={15}/></Link>)}</div>
     {d.inventory&&user.permissions.includes('shop.inventory.view')&&<div className="shop-kpis"><Link data-testid="shop-inventory-kpi-low_stock" to="/workspace/shop/inventory?status=low_stock"><span>{L('low_stock_items')}</span><strong>{d.inventory.low_stock||0}</strong><ArrowRight size={15}/></Link><Link data-testid="shop-inventory-kpi-out_of_stock" to="/workspace/shop/inventory?status=out_of_stock"><span>{L('out_of_stock_items')}</span><strong>{d.inventory.out_of_stock||0}</strong><ArrowRight size={15}/></Link></div>}
     <div className="shop-kpis">{Object.entries(d.orders).map(([key,value]:any)=><Link key={key} data-testid={`shop-order-kpi-${key}`} to={'/workspace/shop/orders'+(key==='total'?'':'?payment_status='+key)}><span>{L(key)}</span><strong>{value}</strong><ArrowRight size={15}/></Link>)}</div>
     {d.finance&&Object.entries(d.finance).map(([currency,totals]:any)=><div className="c360-metrics" key={currency}>{Object.entries(totals).map(([key,value]:any)=><div key={key}><span>{L(key)}</span><strong data-testid={`shop-financial-${key}-${currency}`}>{money(value,currency,language)}</strong></div>)}</div>)}
     {report&&d.best_sellers!==null&&(
      <section className="shop-best-sellers" data-testid="shop-best-sellers">
       <div><h3>{L('best_sellers')}</h3><p>{language==='el'?'Ποσότητες από επαληθευμένες πληρωμένες παραγγελίες του επιλεγμένου διαστήματος.':'Units from provider-verified paid orders in the selected period.'}</p></div>
       {d.best_sellers?.length?<div className="table-wrap"><table><thead><tr><th>{language==='el'?'Προϊόν':'Product'}</th><th>{language==='el'?'Νόμισμα':'Currency'}</th><th>{language==='el'?'Τεμάχια':'Units'}</th>{user.permissions.includes('shop.pricing.view')&&<th>{language==='el'?'Μικτή αξία εμπορευμάτων':'Gross merchandise'}</th>}</tr></thead><tbody>{d.best_sellers.map((item:any,index:number)=><tr key={`${item.product_id}:${item.currency}`} data-testid={`shop-best-seller-${index}`}><td><Link to={bestSellerOrders(item)}>{item.title?.[language]||item.title?.en||item.product_id}</Link><small>{item.sku||item.product_id}</small></td><td>{item.currency}</td><td>{item.units_sold}</td>{user.permissions.includes('shop.pricing.view')&&<td>{typeof item.gross_merchandise_minor==='number'?money(item.gross_merchandise_minor,item.currency,language):'—'}</td>}</tr>)}</tbody></table></div>:<p className="c360-empty">{language==='el'?'Δεν υπάρχουν πληρωμένες παραγγελίες για το διάστημα.':'No paid orders in this period.'}</p>}
      </section>
     )}
     {report&&d.taxonomy_sales&&(
      <>
       <TaxonomySales dimension="category" rows={d.taxonomy_sales.category} period={d.period} language={language} canSeeAmounts={user.permissions.includes('shop.pricing.view')}/>
       <TaxonomySales dimension="brand" rows={d.taxonomy_sales.brand} period={d.period} language={language} canSeeAmounts={user.permissions.includes('shop.pricing.view')}/>
      </>
     )}
     {report&&<dl className="c360-business-grid">{Object.entries(d.definitions).map(([k,v]:any)=><div key={k}><dt>{L(k)}</dt><dd data-testid={`shop-metric-definition-${k}`}>{v}</dd></div>)}</dl>}
    </>
   )}
  </section>
 );
};

const ShopOrders=()=>{
 const{language,error,user}=useApp();const[params,setParams]=useSearchParams();const[data,setData]=useState<any>(null),[selected,setSelected]=useState<any>(null),[q,setQ]=useState(''),[fulfilment,setFulfilment]=useState(''),[dates,setDates]=useState(()=>({start:params.get('start_date')||'',end:params.get('end_date')||''})),[orderIds,setOrderIds]=useState(()=>({customer:params.get('customer_id')||'',dealer:params.get('dealer_org_id')||'',product:params.get('product_id')||'',assigned:params.get('assigned_user_id')||'',brand:params.get('brand_id')||'',category:params.get('category_id')||''})),[page,setPage]=useState(1),[note,setNote]=useState(''),[noteRevision,setNoteRevision]=useState(0),[savingNote,setSavingNote]=useState(false);const status=params.get('payment_status')||'',providerVerified=params.get('provider_verified')==='true',brandUnassigned=params.get('brand_unassigned')==='true',categoryUnassigned=params.get('category_unassigned')==='true';
 const canSeeLicences=user.permissions.includes('shop.licenses.view');
 const activation=canSeeLicences?params.get('activation')||'':'';
 const changeActivation=(value:string)=>{
  setParams(previous=>{
   const next=new URLSearchParams(previous);
   if(value){next.set('activation',value);next.delete('payment_status');}
   else next.delete('activation');
   return next;
  });setPage(1);
 };
 const[ordersLoading,setOrdersLoading]=useState(true),[ordersFailed,setOrdersFailed]=useState(false),[ordersRetry,setOrdersRetry]=useState(0);
 useResourceEffect(()=>{let cancelled=false;setOrdersLoading(true);setOrdersFailed(false);const filters=new URLSearchParams({page:String(page),page_size:'25'});if(q.trim())filters.set('q',q.trim());if(orderIds.customer)filters.set('customer_id',orderIds.customer);if(orderIds.dealer)filters.set('dealer_org_id',orderIds.dealer);if(orderIds.product)filters.set('product_id',orderIds.product);if(orderIds.assigned)filters.set('assigned_user_id',orderIds.assigned);if(orderIds.brand)filters.set('brand_id',orderIds.brand);if(orderIds.category)filters.set('category_id',orderIds.category);if(brandUnassigned)filters.set('brand_unassigned','true');if(categoryUnassigned)filters.set('category_unassigned','true');if(status)filters.set('payment_status',status);if(activation)filters.set('activation',activation);if(providerVerified)filters.set('provider_verified','true');if(fulfilment)filters.set('fulfilment_status',fulfilment);if(dates.start)filters.set('start_date',dates.start);if(dates.end)filters.set('end_date',dates.end);const timer=window.setTimeout(()=>api('/shop/management/orders?'+filters).then(rows=>{if(!cancelled)setData(rows);}).catch(()=>{if(!cancelled){setData(null);setOrdersFailed(true);}}).finally(()=>{if(!cancelled)setOrdersLoading(false);}),200);return()=>{cancelled=true;window.clearTimeout(timer);};},[q,status,activation,providerVerified,brandUnassigned,categoryUnassigned,fulfilment,dates.start,dates.end,orderIds.customer,orderIds.dealer,orderIds.product,orderIds.assigned,orderIds.brand,orderIds.category,page,ordersRetry]);
 const openOrder=(row:any)=>{setSelected(row);setNote(row.internal_note||'');setNoteRevision(row.note_revision||0);};
 // Notification and dashboard clicks load the *exact* scoped order even if
 // it is not on the currently visible orders page.
 const selectedOrderId=params.get('order')||'';
 useEffect(()=>{setSelected(null);if(!selectedOrderId)return;
  let active=true;
  api('/shop/management/orders/'+encodeURIComponent(selectedOrderId))
   .then(row=>{if(active)openOrder(row)}).catch(e=>{if(active)error(e);});
  return()=>{active=false};
 },[selectedOrderId,error]);
 const showOrder=(row:any)=>setParams(current=>{
  const next=new URLSearchParams(current);next.set('order',row.id);return next;
 });
 const closeOrder=()=>{setSelected(null);setParams(current=>{
  const next=new URLSearchParams(current);next.delete('order');return next;
 });};
 const saveNote=async(e:React.FormEvent)=>{e.preventDefault();if(!selected||savingNote)return;setSavingNote(true);try{const updated=await api(`/shop/management/orders/${selected.id}/internal-note`,'PUT',{note,revision:noteRevision});setSelected((current:any)=>current?.id===updated.id?updated:current);setNote(updated.internal_note||'');setNoteRevision(updated.note_revision||0);setData((current:any)=>current?{...current,items:current.items.map((row:any)=>row.id===updated.id?updated:row)}:current);toast.success(language==='el'?'Αποθηκεύτηκε':'Saved');}catch(e){error(e);}finally{setSavingNote(false);}};
 const totalPages=Math.max(1,Math.ceil((data?.total||0)/(data?.page_size||25)));
 return <section data-testid="shop-orders-panel"><div className="c360-section-top"><h2>{shopLabel('orders',language)}</h2><select data-testid="shop-orders-status" aria-label={language==='el'?'Κατάσταση πληρωμής':'Payment status'} value={status} onChange={e=>{setParams(previous=>{const next=new URLSearchParams(previous);if(e.target.value&&e.target.value!=='paid')next.delete('activation');if(e.target.value)next.set('payment_status',e.target.value);else next.delete('payment_status');return next;});setPage(1);}}><option value="">{shopLabel('all',language)}</option>{['pending','paid','failed','expired','refunded','partially_refunded'].map(s=><option key={s} value={s}>{s==='pending'?(language==='el'?'Σε αναμονή εκτέλεσης':'Pending fulfilment'):shopLabel(s,language)}</option>)}</select></div>{(orderIds.brand||orderIds.category||brandUnassigned||categoryUnassigned)&&<p className="c360-gate" data-testid="shop-report-taxonomy-filter">{language==='el'?'Εφαρμόστηκε φίλτρο αναφοράς κατηγορίας/μάρκας':'Category/brand report filter applied'} <button type="button" onClick={()=>{setParams(previous=>{const next=new URLSearchParams(previous);['brand_id','category_id','brand_unassigned','category_unassigned'].forEach(key=>next.delete(key));return next;});setOrderIds({...orderIds,brand:'',category:''});setPage(1);}}>{language==='el'?'Αφαίρεση φίλτρου':'Clear report filter'}</button></p>}<div className="shop-order-filters"><input data-testid="shop-orders-search" aria-label={language==='el'?'Αναζήτηση παραγγελιών':'Search orders'} placeholder={language==='el'?'Αριθμός, κωδικός πελάτη, SKU ή προϊόν':'Order number, customer ID, SKU or product'} value={q} onChange={e=>{setQ(e.target.value);setPage(1);}}/>{Object.entries({customer:"Customer ID",dealer:"Dealer ID",product:"Product ID",assigned:"Assigned staff ID"}).map(([kind,label])=><input key={kind} data-testid={`shop-orders-${kind}`} aria-label={language==="el"?({customer:"Κωδικός πελάτη",dealer:"Κωδικός εμπόρου",product:"Κωδικός προϊόντος",assigned:"Υπεύθυνος χρήστης"} as any)[kind]:label} placeholder={language==="el"?({customer:"Πελάτης",dealer:"Έμπορος",product:"Προϊόν",assigned:"Υπεύθυνος"} as any)[kind]:label} value={(orderIds as any)[kind]} onChange={e=>{setOrderIds({...orderIds,[kind]:e.target.value});setPage(1);}}/>)}{canSeeLicences&&<ActivationFilter language={language} value={activation} onChange={changeActivation}/>}<select data-testid="shop-orders-fulfilment" aria-label={language==='el'?'Κατάσταση εκτέλεσης':'Fulfilment status'} value={fulfilment} onChange={e=>{setFulfilment(e.target.value);setPage(1);}}><option value="">{language==='el'?'Όλες οι εκτελέσεις':'All fulfilment states'}</option>{['not_started','pending','processing','partially_fulfilled','fulfilled','shipped','completed','cancelled'].map(s=><option key={s} value={s}>{s==='pending'?(language==='el'?'Σε αναμονή εκτέλεσης':'Pending fulfilment'):shopLabel(s,language)}</option>)}</select><input data-testid="shop-orders-start-date" type="date" aria-label={language==='el'?'Από ημερομηνία':'Start date'} value={dates.start} onChange={e=>{setDates({...dates,start:e.target.value});setPage(1);}}/><input data-testid="shop-orders-end-date" type="date" aria-label={language==='el'?'Έως ημερομηνία':'End date'} value={dates.end} onChange={e=>{setDates({...dates,end:e.target.value});setPage(1);}}/></div>{ordersLoading?<p role="status">{language==='el'?'Φόρτωση παραγγελιών…':'Loading orders…'}</p>:ordersFailed?<div role="alert"><p>{language==='el'?'Αποτυχία φόρτωσης παραγγελιών':'Orders could not be loaded'}</p><Button type="button" onClick={()=>setOrdersRetry(x=>x+1)}>{language==='el'?'Δοκιμάστε ξανά':'Retry'}</Button></div>:data?.items.length?<><div className="table-wrap"><table><thead><tr>{['reference','customer','date','payment_status','fulfilment_status','amount','actions'].map(k=><th key={k}>{shopLabel(k,language)}</th>)}</tr></thead><tbody>{data.items.map((r:any)=><tr key={r.id} data-testid={`shop-order-${r.id}`}><td><strong>{r.order_no||r.id.slice(0,8)}</strong><small>{r.id.slice(0,8)}</small></td><td>{r.customer_name||r.customer_id||r.buyer_customer_id||'—'}</td><td><DateText value={r.created_at}/></td><td><Badge value={r.payment_status}/>
      {['revolut','stripe'].includes(r.provider)&&<small data-testid={'shop-order-provider-'+r.id} style={{display:'block'}}>
       {r.provider==='revolut'?'Revolut Business':'Stripe'}
      </small>}
     </td><td><FulfilmentBadge value={r.fulfilment_status||'not_started'} language={language}/>{r.payment_status==='paid'&&['pending','partial'].includes(r.tool_registration_status)&&<small style={{display:'block'}}>{language==='el'?'Εκκρεμεί καταχώριση εργαλείου':'Tool registration pending'}</small>}{canSeeLicences&&<OrderProgress order={r} language={language}/>}</td><td>{typeof r.total_minor==='number'?money(r.total_minor,r.currency||'EUR',language):typeof r.subtotal_minor==='number'?money(r.subtotal_minor,r.currency||'EUR',language):'—'}</td><td><Button variant="secondary small" data-testid={`shop-order-open-${r.id}`} onClick={()=>showOrder(r)}>{language==='el'?'Άνοιγμα':'Open'}</Button></td></tr>)}</tbody></table></div><div className="shop-pagination"><span>{language==='el'?`${data.total} παραγγελίες · σελίδα ${page} από ${totalPages}`:`${data.total} orders · page ${page} of ${totalPages}`}</span><Button variant="secondary small" data-testid="shop-orders-prev" disabled={page<=1} onClick={()=>setPage(page-1)}>{language==='el'?'Προηγούμενη':'Previous'}</Button><Button variant="secondary small" data-testid="shop-orders-next" disabled={page>=totalPages} onClick={()=>setPage(page+1)}>{language==='el'?'Επόμενη':'Next'}</Button></div></>:<p className="c360-empty" data-testid="shop-orders-empty">{shopLabel('empty',language)}</p>}
 {selected&&<Modal open onClose={()=>{if(!savingNote)closeOrder();}} title={selected.order_no||selected.id}><div className="shop-order-detail-grid"><div><small>{language==='el'?'Πελάτης':'Customer'}</small><strong>{selected.customer_name||selected.customer_id||selected.buyer_customer_id||'—'}</strong></div><div><small>{language==='el'?'Έμπορος':'Dealer'}</small><strong>{selected.dealer_org_id||'—'}</strong></div><div><small>{language==='el'?'Ημερομηνία':'Order date'}</small><strong><DateText value={selected.created_at}/></strong></div><div><small>{language==='el'?'Υπεύθυνος':'Assigned staff'}</small><strong>{selected.assigned_user_id||'—'}</strong></div></div><div className="c360-section-top"><Badge value={selected.payment_status}/>
      {['revolut','stripe'].includes(selected.provider)&&<strong data-testid="shop-order-payment-provider">
       {selected.provider==='revolut'?'Revolut Business':'Stripe'}
      </strong>}<FulfilmentBadge value={selected.fulfilment_status||'not_started'} language={language}/></div><h3>{language==='el'?'Προϊόντα':'Items'}</h3><div className="sales-quote-item-list">{(selected.items||[]).map((item:any,index:number)=><div data-testid={`shop-order-item-${index}`} key={item.id||`${item.sku}-${index}`}><strong>{item.title||item.name}</strong><small>{item.sku||'—'} · {language==='el'?'Ποσότητα':'Qty'} {item.quantity}</small><span>{user.permissions.includes('shop.pricing.view')?money(item.line_total_minor??((item.price_minor||item.unit_price_minor||0)*Number(item.quantity||0)-(item.discount_minor||0)),selected.currency||'EUR',language):''}</span></div>)}</div>{user.permissions.includes('shop.pricing.view')&&<dl className="c360-business-grid">{[['subtotal_minor',selected.subtotal_minor],['discount_minor',selected.discount_minor],['tax_minor',selected.tax_minor],['shipping_minor',selected.shipping_minor],['total_minor',selected.total_minor??selected.amount_total_minor],['refunded_minor',selected.refunded_minor]].filter(([,value]:any)=>typeof value==='number').map(([key,value]:any)=><div key={key}><dt>{shopLabel(key,language)}</dt><dd>{money(value,selected.currency||'EUR',language)}</dd></div>)}</dl>}{selected.promotion_code&&<p><strong>{language==='el'?'Κουπόνι':'Coupon'}:</strong> {selected.promotion_code}{selected.promotion_name?` · ${selected.promotion_name}`:''}</p>}{selected.customer_note&&<p><strong>{language==='el'?'Σημείωση πελάτη':'Customer note'}:</strong> {selected.customer_note}</p>}{selected.payment_id&&<p><strong>{language==='el'?'Πληρωμή':'Payment'}:</strong> {selected.payment_id}</p>}{selected.invoice_id&&<p><strong>{language==='el'?'Τιμολόγιο':'Invoice'}:</strong> {selected.invoice_id}</p>}{selected.shipment_ids?.length>0&&<p><strong>{language==='el'?'Αποστολές':'Shipments'}:</strong> {selected.shipment_ids.join(', ')}</p>}{selected.shipping_address&&<details><summary>{language==='el'?'Διεύθυνση αποστολής':'Shipping address'}</summary><pre>{JSON.stringify(selected.shipping_address,null,2)}</pre></details>}{selected.billing_address&&<details><summary>{language==='el'?'Διεύθυνση χρέωσης':'Billing address'}</summary><pre>{JSON.stringify(selected.billing_address,null,2)}</pre></details>}{user.roles?.includes('super_admin')&&user.permissions.includes('shop.orders.manage')&&
       <DeliveryPage key={'delivery-'+selected.id+'-'+selected.download_revision} order={selected} updated={(patch:any)=>{setSelected((old:any)=>old?.id===selected.id?{...old,...patch}:old);setOrdersRetry(value=>value+1);}}/>}
      <OrderToolRegistration key={'tool-'+selected.id} order={selected} onChanged={changed=>{
       setSelected((current:any)=>current?.id===selected.id?{...current,...changed}:current);setOrdersRetry(value=>value+1);
      }}/>
      {user.permissions.includes('shop.licenses.assign')&&user.permissions.includes('licenses.write')&&<OrderLicencePanel key={selected.id} order={selected} onChanged={changed=>{setSelected((current:any)=>current?.id===selected.id?{...current,...changed}:current);setOrdersRetry(value=>value+1);}}/>}{user.permissions.includes('shop.refunds.view')&&<OrderRefundPanel key={selected.id} order={selected}/>}<ShipmentPanel order={selected} canManage={user.permissions.includes('shop.orders.fulfil')} onOrderChanged={changed=>setSelected((current:any)=>current?{...current,...changed}:current)}/>{user.permissions.includes('customer.read')&&(selected.buyer_customer_id||selected.customer_id)&&<Link data-testid="shop-order-customer" className="btn secondary" to={`/workspace/customers/${selected.buyer_customer_id||selected.customer_id}`}>Customer 360°<ArrowRight size={15}/></Link>}{user.permissions.includes('shop.orders.manage')&&<form className="shop-order-note-form" onSubmit={saveNote}><Field label={language==='el'?'Εσωτερική σημείωση':'Internal note'}><textarea data-testid="shop-order-internal-note" maxLength={4000} disabled={savingNote} value={note} onChange={e=>setNote(e.target.value)}/></Field><Button data-testid="shop-order-note-save" disabled={savingNote}><Save size={15}/>{language==='el'?'Αποθήκευση σημείωσης':'Save note'}</Button></form>}</Modal>}
 </section>;
};
const ShopSettings=()=>{
 const edit=useEditConfirmation();
 const{language,error}=useApp();const[d,setD]=useState<any>(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false),[reload,setReload]=useState(0);
 useResourceEffect(()=>{let cancelled=false;setFailed(false);api('/shop/management/settings').then(row=>{if(!cancelled)setD(row);}).catch(()=>{if(!cancelled)setFailed(true);});return()=>{cancelled=true;};},[reload]);
 if(!d)return failed?<div role="alert"><p>{language==='el'?'Αποτυχία φόρτωσης ρυθμίσεων':'Settings could not be loaded'}</p><Button type="button" onClick={()=>setReload(x=>x+1)}>{language==='el'?'Δοκιμάστε ξανά':'Retry'}</Button></div>:<p role="status">{language==='el'?'Φόρτωση ρυθμίσεων…':'Loading settings…'}</p>;
 const shippingSaved=(next:any)=>setD((current:any)=>({...current,revision:next.revision,shipping_methods:next.shipping_methods}));
 return <section>{edit.dialog}<h2>{shopLabel('settings',language)}</h2><p className="c360-gate" data-testid="shop-settings-gates">{shopLabel('gate',language)}</p><form onSubmit={async e=>{e.preventDefault();if(busy||(!edit.quick&&reason.trim().length<5))return;
  const summary=language==='el'?(d.storefront_enabled?'Ενεργό κατάστημα':'Απενεργοποιημένο κατάστημα'):(d.storefront_enabled?'Storefront enabled':'Storefront disabled');
  if(!await edit.ask('save',summary+' · '+d.price_precedence.join(' → '),d.revision))return;
  setBusy(true);try{setD(await api('/shop/management/settings','PUT',{revision:d.revision,storefront_enabled:d.storefront_enabled,price_precedence:d.price_precedence,reason:edit.note(reason,'save','storefront settings',d.revision)}));toast.success('Saved / Αποθηκεύτηκε');setReason('');}catch(e){error(e);}finally{setBusy(false);}}}><label className="checkbox-label"><input data-testid="shop-storefront-enabled" type="checkbox" checked={d.storefront_enabled} disabled={busy} onChange={e=>setD({...d,storefront_enabled:e.target.checked})}/>Storefront enabled / Ενεργό κατάστημα</label><div className="c360-metrics"><div><span>Currency</span><strong data-testid="shop-currency">{d.currency}</strong></div><div><span>Guest checkout</span><strong data-testid="shop-guest-checkout">Disabled</strong></div></div><h3>Price precedence / Προτεραιότητα τιμών</h3>{d.price_precedence.map((p:string,i:number)=><div className="shop-precedence" key={p}><span>{i+1}. {p}</span>{[-1,1].map(delta=><button type="button" data-testid={`shop-precedence-${p}-${delta===-1?'up':'down'}`} aria-label={delta===-1?'Move up':'Move down'} key={delta} disabled={busy||p==='retail'||i+delta<0||i+delta>=d.price_precedence.length-1} onClick={()=>{const next=[...d.price_precedence];[next[i],next[i+delta]]=[next[i+delta],next[i]];setD({...d,price_precedence:next});}}>{delta===-1?<ChevronUp size={16}/>:<ChevronDown size={16}/>}</button>)}</div>)}{!edit.quick&&<Field label="Reason / Αιτιολογία"><textarea data-testid="shop-settings-reason" required minLength={5} maxLength={1000} disabled={busy} value={reason} onChange={e=>setReason(e.target.value)}/></Field>}<Button data-testid="shop-settings-save" disabled={busy||(!edit.quick&&reason.trim().length<5)}><Save size={15}/>{language==='el'?'Αποθήκευση':'Save'}</Button></form><ShippingMethodsPanel revision={d.revision} methods={d.shipping_methods||[]} onSaved={shippingSaved} disabled={busy}/></section>;
};

function DeliveryPage({order,updated}:any){
 const {language,error}=useApp(),el=language==='el';
 const [url,setUrl]=useState(order.download_page||''),[busy,setBusy]=useState(false);
 const paid=order.payment_status==='paid'&&order.verified_source==='provider_api';
 if(!paid&&!order.download_page)return null;
 const save=async(value:string)=>{
  setBusy(true);
  try{
   updated(await api('/shop/management/orders/'+encodeURIComponent(order.id)+'/download-page','PUT',{url:value,revision:order.download_revision||0}));
   toast.success(el?'Αποθηκεύτηκε':'Saved');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <details>
  <summary>{el?'Σελίδα λήψης λογισμικού':'Software download page'}</summary>
  <p>{el?'Μόνο επαληθευμένη δημόσια σελίδα κατασκευαστή HTTPS, χωρίς κωδικούς ή παραμέτρους.':'Use a verified public HTTPS vendor page without keys or parameters.'}</p>
  <input type="url" aria-label={el?'Διεύθυνση κατασκευαστή':'Vendor URL'} disabled={!paid||busy} value={url} onChange={event=>setUrl(event.target.value)} maxLength={500}/>
  {paid&&<button type="button" className="btn small" disabled={busy||!url.trim()} onClick={()=>void save(url.trim())}>{el?'Αποθήκευση':'Save link'}</button>}
  {order.download_page&&<button type="button" className="btn secondary small" disabled={busy} onClick={()=>void save('')}>{el?'Αφαίρεση':'Remove link'}</button>}
 </details>;
}
