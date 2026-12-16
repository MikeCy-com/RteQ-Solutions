import React,{useState} from 'react';
import {Download} from 'lucide-react';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {useApp} from '../../context';
import {Button,HelpHint} from '../Elements';
import {businessHint} from '../../business-hints';
import {money} from '../customer360/FinancePanel';

export default function SalesProductPerformance({canView,refreshKey}:{canView:boolean;refreshKey:number}){
 const{language,error}=useApp();
 const[month,setMonth]=useState(()=>new Date().toISOString().slice(0,7));
 const[page,setPage]=useState(1);
 const[data,setData]=useState<any>(null);
 const[loadFailed,setLoadFailed]=useState(false);
 const[exportBusy,setExportBusy]=useState(false);
 const t=(en:string,el:string)=>language==='el'?el:en;
 useResourceEffect(()=>{
  let current=true;setData(null);setLoadFailed(false);
  if(canView)api(`/sales/reports/products?month=${month}&page=${page}&page_size=20`).then(result=>{if(current)setData(result);}).catch(e=>{if(current){setLoadFailed(true);error(e);}});
  return()=>{current=false;};
 },[canView,month,page,refreshKey]);
 if(!canView)return null;
 const pageSize=Number(data?.page_size)||20,total=Number(data?.total)||0,totalPages=Math.max(1,Math.ceil(total/pageSize));
 const exportReport=async()=>{
  setExportBusy(true);
  try{await download(`/sales/reports/products.csv?month=${month}`,`rteq-sales-products-${month}.csv`);}
  catch(e){error(e);}
  finally{setExportBusy(false);}
 };
 return <section className="sales-product-report" data-testid="sales-product-report">
  <div className="c360-section-top"><div><h2>{t('Product performance · online Shop','Απόδοση προϊόντων · ηλεκτρονικό κατάστημα')}</h2><p>{t('Provider-verified Shop orders in the selected UTC month. Values use pre-tax line prices before order-level refunds; product-level refund allocation is unavailable. POS and direct/partner sales are excluded. Currencies are shown separately.','Επαληθευμένες από τον πάροχο παραγγελίες ηλεκτρονικού καταστήματος στον επιλεγμένο μήνα UTC. Τα ποσά χρησιμοποιούν προ φόρου τιμές γραμμών πριν από επιστροφές σε επίπεδο παραγγελίας· δεν είναι διαθέσιμη η κατανομή επιστροφών ανά προϊόν. Εξαιρούνται POS και άμεσες/συνεργατικές πωλήσεις. Τα νομίσματα εμφανίζονται ξεχωριστά.')}</p></div><div className="sales-product-report-actions"><label>{t('UTC month','Μήνας UTC')}<input type="month" value={month} onChange={e=>{setMonth(e.target.value);setPage(1);}} data-testid="sales-product-report-month"/></label><Button type="button" variant="secondary small" disabled={!data||exportBusy} onClick={exportReport} data-testid="sales-product-report-export"><Download size={14}/>{exportBusy?t('Preparing…','Προετοιμασία…'):t('Export CSV','Εξαγωγή CSV')}</Button></div></div>
  {!data?<p className="sales-actuals-empty">{loadFailed?t('The product report could not be loaded.','Δεν ήταν δυνατή η φόρτωση της αναφοράς προϊόντων.'):t('Loading product performance…','Φόρτωση απόδοσης προϊόντων…')}</p>:<>
   {data.items?.length?<div className="sales-product-table-wrap"><table className="sales-product-table"><thead><tr><th>{t('Product','Προϊόν')}</th><th>{t('Brand ID','Κωδικός μάρκας')}</th><th>{t('Category IDs','Κωδικοί κατηγορίας')}</th><th>{t('Currency','Νόμισμα')}<HelpHint title={t('Currency','Νόμισμα')} content={businessHint('currency',language)}/></th><th>{t('Paid orders','Πληρωμένες παραγγελίες')}</th><th>{t('Units','Τεμάχια')}</th><th>{t('Original gross merchandise','Αρχική αξία προϊόντων')}<HelpHint title={t('Gross merchandise','Μικτή αξία εμπορευμάτων')} content={businessHint('sales_product_gross',language)}/></th></tr></thead><tbody>{data.items.map((row:any)=><tr key={`${row.product_id}-${row.currency}`} data-testid={`sales-product-row-${row.product_id}-${row.currency}`}><th><strong>{row.title||row.product_id}</strong><small>{row.sku||row.product_id}</small></th><td>{row.brand_id||'—'}</td><td>{row.category_ids?.length?row.category_ids.join(', '):'—'}</td><td>{row.currency}</td><td>{row.verified_order_count}</td><td>{row.units_sold}</td><td>{money(Number(row.gross_merchandise_minor)||0,row.currency,language)}</td></tr>)}</tbody></table></div>:<p className="sales-actuals-empty">{t('No verified Shop product sales were recorded for this month.','Δεν καταγράφηκαν επαληθευμένες πωλήσεις προϊόντων για αυτόν τον μήνα.')}</p>}
   <div className="sales-product-pagination"><span>{total?t(`Showing ${(page-1)*pageSize+1}–${Math.min(page*pageSize,total)} of ${total} product/currency rows`,`Εμφάνιση ${(page-1)*pageSize+1}–${Math.min(page*pageSize,total)} από ${total} γραμμές προϊόντος/νομίσματος`):t('0 product/currency rows','0 γραμμές προϊόντος/νομίσματος')}</span><div><Button type="button" variant="secondary small" disabled={page<=1} onClick={()=>setPage(value=>value-1)} data-testid="sales-product-report-previous">{t('Previous','Προηγούμενη')}</Button><span>{page} / {totalPages}</span><Button type="button" variant="secondary small" disabled={page>=totalPages} onClick={()=>setPage(value=>value+1)} data-testid="sales-product-report-next">{t('Next','Επόμενη')}</Button></div></div>
  </>}
 </section>;
}
