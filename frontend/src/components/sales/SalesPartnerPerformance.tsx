import React,{useState} from 'react';
import {Download} from 'lucide-react';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {useApp} from '../../context';
import {Button,HelpHint} from '../Elements';
import {businessHint} from '../../business-hints';
import {money} from '../customer360/FinancePanel';

export default function SalesPartnerPerformance({canView,refreshKey}:{canView:boolean;refreshKey:number}){
 const{language,error}=useApp();
 const[month,setMonth]=useState(()=>new Date().toISOString().slice(0,7));
 const[page,setPage]=useState(1);
 const[data,setData]=useState<any>(null);
 const[loadFailed,setLoadFailed]=useState(false);
 const[exportBusy,setExportBusy]=useState(false);
 const t=(en:string,el:string)=>language==='el'?el:en;
 useResourceEffect(()=>{
  let current=true;setData(null);setLoadFailed(false);
  if(canView)api(`/sales/reports/partners?month=${month}&page=${page}&page_size=20`).then(result=>{if(current)setData(result);}).catch(e=>{if(current){setLoadFailed(true);error(e);}});
  return()=>{current=false;};
 },[canView,month,page,refreshKey]);
 if(!canView)return null;
 const pageSize=Number(data?.page_size)||20,total=Number(data?.total)||0,totalPages=Math.max(1,Math.ceil(total/pageSize));
 const exportReport=async()=>{
  setExportBusy(true);
  try{await download(`/sales/reports/partners.csv?month=${month}`,`rteq-sales-partners-${month}.csv`);}
  catch(e){error(e);}
  finally{setExportBusy(false);}
 };
 return <section className="sales-partner-report" data-testid="sales-partner-report">
  <div className="c360-section-top"><div><h2>{t('Partner performance · verified online Shop','Απόδοση συνεργατών · επαληθευμένο ηλεκτρονικό κατάστημα')}</h2><p>{t('Dealer/reseller online orders by UTC payment month. Net collected includes tax and shipping less provider-confirmed refunds. This is not a commission or payout report; POS and direct Sales orders are excluded. Currencies are shown separately.','Παραγγελίες μεταπωλητών ανά μήνα πληρωμής UTC. Οι καθαρές εισπράξεις περιλαμβάνουν φόρους και αποστολή μείον τις επιστροφές που επιβεβαίωσε ο πάροχος. Δεν αποτελεί αναφορά προμηθειών ή πληρωμών συνεργατών· εξαιρούνται POS και άμεσες πωλήσεις. Τα νομίσματα εμφανίζονται ξεχωριστά.')}</p></div><div className="sales-product-report-actions"><label>{t('UTC month','Μήνας UTC')}<input type="month" value={month} onChange={e=>{setMonth(e.target.value);setPage(1);}} data-testid="sales-partner-report-month"/></label><Button type="button" variant="secondary small" disabled={!data||exportBusy} onClick={exportReport} data-testid="sales-partner-report-export"><Download size={14}/>{exportBusy?t('Preparing…','Προετοιμασία…'):t('Export CSV','Εξαγωγή CSV')}</Button></div></div>
  {!data?<p className="sales-actuals-empty">{loadFailed?t('The partner report could not be loaded.','Δεν ήταν δυνατή η φόρτωση της αναφοράς συνεργατών.'):t('Loading partner performance…','Φόρτωση απόδοσης συνεργατών…')}</p>:<>
   {data.items?.length?<div className="sales-product-table-wrap"><table className="sales-product-table"><thead><tr><th>{t('Partner','Συνεργάτης')}</th><th>{t('Currency','Νόμισμα')}<HelpHint title={t('Currency','Νόμισμα')} content={businessHint('currency',language)}/></th><th>{t('Verified orders','Επαληθευμένες παραγγελίες')}</th><th>{t('Gross merchandise','Μικτό εμπόρευμα')}<HelpHint title={t('Gross merchandise','Μικτή αξία εμπορευμάτων')} content={businessHint('sales_partner_gross',language)}/></th><th>{t('Provider-confirmed refunds','Επιστροφές επιβεβαιωμένες από πάροχο')}</th><th>{t('Net collected · tax and shipping included','Καθαρές εισπράξεις · περιλαμβάνονται φόροι και αποστολή')}<HelpHint title={t('Dealer revenue','Έσοδα αντιπροσώπων')} content={businessHint('sales_partner_net',language)}/></th><th>{t('Units sold','Πωληθέντα τεμάχια')}</th></tr></thead><tbody>{data.items.map((row:any)=><tr key={`${row.dealer_org_id}-${row.currency}`} data-testid={`sales-partner-row-${row.dealer_org_id}-${row.currency}`}><th><strong>{row.dealer_name||row.dealer_org_id}</strong><small>{row.dealer_org_id}</small></th><td>{row.currency}</td><td>{row.verified_order_count}</td><td>{money(Number(row.gross_merchandise_minor)||0,row.currency,language)}</td><td>{money(Number(row.provider_refunded_minor)||0,row.currency,language)}</td><td>{money(Number(row.net_collected_minor)||0,row.currency,language)}</td><td>{row.units_sold}</td></tr>)}</tbody></table></div>:<p className="sales-actuals-empty">{t('No verified partner Shop sales were recorded for this month.','Δεν καταγράφηκαν επαληθευμένες πωλήσεις ηλεκτρονικού καταστήματος συνεργατών για αυτόν τον μήνα.')}</p>}
   <div className="sales-product-pagination"><span>{total?t(`Showing ${(page-1)*pageSize+1}–${Math.min(page*pageSize,total)} of ${total} partner/currency rows`,`Εμφάνιση ${(page-1)*pageSize+1}–${Math.min(page*pageSize,total)} από ${total} γραμμές συνεργάτη/νομίσματος`):t('0 partner/currency rows','0 γραμμές συνεργάτη/νομίσματος')}</span><div><Button type="button" variant="secondary small" disabled={page<=1} onClick={()=>setPage(value=>value-1)} data-testid="sales-partner-report-previous">{t('Previous','Προηγούμενη')}</Button><span>{page} / {totalPages}</span><Button type="button" variant="secondary small" disabled={page>=totalPages} onClick={()=>setPage(value=>value+1)} data-testid="sales-partner-report-next">{t('Next','Επόμενη')}</Button></div></div>
  </>}
 </section>;
}
