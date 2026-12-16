import React, {useState} from 'react';
import {ChevronDown,ChevronUp,Download} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button, Field, DateText, HelpHint} from '../Elements';
import {businessHint} from '../../business-hints';
import EuroInput from '../EuroInput';
import {money} from '../customer360/FinancePanel';
import {salesTargetExportFilename,salesTargetExportUrl} from './salesTargetExport';
import {salesTargetHistoryUrl} from './salesTargetHistory';

export default function SalesTargetsPanel({canView, canManage, canAssign, refreshKey, defaultCurrency='EUR'}:{
  canView:boolean; canManage:boolean; canAssign:boolean; refreshKey:number; defaultCurrency?:string;
}) {
  const {language, error} = useApp();
  const [month, setMonth] = useState(()=>{
    const date=new Date();
    return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}`;
  });
  const [ownerUserId, setOwnerUserId] = useState('');
  const [owners, setOwners] = useState<any[]>([]);
  const [data, setData] = useState<any>(null);
  const [historyOpen,setHistoryOpen]=useState(false);
  const [historyData,setHistoryData]=useState<any>(null);
  const [historyPage,setHistoryPage]=useState(1);
  const [targetCurrency, setTargetCurrency] = useState(defaultCurrency);
  const [targetMinor, setTargetMinor] = useState('');
  const [busy, setBusy] = useState(false);
  const [exportBusy, setExportBusy] = useState(false);
  const t=(en:string,el:string)=>language==='el'?el:en;

  const load=()=>api(`/sales/targets?month=${month}${ownerUserId?`&owner_user_id=${encodeURIComponent(ownerUserId)}`:''}`).then(result=>{setData(result);return result;}).catch(error);
  useResourceEffect(()=>{
    let current=true;
    setData(null);
    if(canView)api(`/sales/targets?month=${month}${ownerUserId?`&owner_user_id=${encodeURIComponent(ownerUserId)}`:''}`).then(result=>{if(current)setData(result);}).catch(error);
    return ()=>{current=false;};
  },[canView,month,ownerUserId,refreshKey]);
  useResourceEffect(()=>{
    let current=true;
    setHistoryData(null);
    if(canView&&historyOpen)api(salesTargetHistoryUrl(month,ownerUserId,historyPage)).then(result=>{if(current)setHistoryData(result);}).catch(failure=>{if(current)error(failure);});
    return ()=>{current=false;};
  },[canView,historyOpen,month,ownerUserId,historyPage,refreshKey]);
  useResourceEffect(()=>{if(canManage&&canAssign)api('/sales/owners').then(setOwners).catch(error);},[canManage,canAssign]);

  if(!canView)return null;
  const currencies=Array.from(new Set([defaultCurrency,...(data?.targets||[]).map((row:any)=>row.currency),...Object.keys(data?.actuals_by_currency||{})])).sort();
  const targetOwnerId=data?.owner_user_id||ownerUserId||'';
  const save=async(e:React.FormEvent<HTMLFormElement>)=>{
    e.preventDefault();
    const target_minor=Number(targetMinor||0);
    if(!Number.isSafeInteger(target_minor)||target_minor<1)return;
    const current=(data?.targets||[]).find((row:any)=>row.currency===targetCurrency&&(row.owner_user_id||'')===targetOwnerId);
    setBusy(true);
    try{
      await api(`/sales/targets/${month}/${targetCurrency}`,'PUT',{
        target_minor,revision:current?.revision||0,owner_user_id:ownerUserId||null,
      });
      setTargetMinor('');
      await load();
      toast.success(t('Monthly target saved.','Αποθηκεύτηκε ο μηνιαίος στόχος.'));
    }catch(e){error(e);}finally{setBusy(false);}
  };
  const exportTargets=async()=>{
    setExportBusy(true);
    try{await download(salesTargetExportUrl(month,ownerUserId),salesTargetExportFilename(month,ownerUserId));}
    catch(e){error(e);}
    finally{setExportBusy(false);}
  };

  return <section className="sales-targets" aria-label={t('Monthly sales targets','Μηνιαίοι στόχοι πωλήσεων')} data-testid="sales-targets">
    <div className="c360-section-top"><div>
      <h2>{t(ownerUserId?'Monthly salesperson collection target':'Monthly collection target',ownerUserId?'Μηνιαίος στόχος εισπράξεων πωλητή':'Μηνιαίος στόχος εισπράξεων')}</h2>
      <p>{t('Progress counts paid orders net of current provider-confirmed refunds. Team totals include verified online Shop orders. Individual totals include orders explicitly attributed by a Sales Manager to a Won opportunity. Amounts include tax and shipping; POS is not yet connected.','Η πρόοδος υπολογίζει πληρωμένες παραγγελίες μείον τις τρέχουσες επιστροφές που επιβεβαίωσε ο πάροχος. Τα ομαδικά σύνολα περιλαμβάνουν επαληθευμένες παραγγελίες του ηλεκτρονικού καταστήματος. Τα ατομικά σύνολα περιλαμβάνουν παραγγελίες που αποδόθηκαν ρητά από υπεύθυνο πωλήσεων σε κερδισμένη ευκαιρία. Τα ποσά περιλαμβάνουν φόρο και αποστολή· το POS δεν έχει συνδεθεί ακόμη.')}</p>
    </div><div className="sales-target-filters">
      {canManage&&canAssign&&<label>{t('Target owner','Υπεύθυνος στόχου')}<select value={ownerUserId} disabled={busy||exportBusy} onChange={e=>{setData(null);setHistoryPage(1);setOwnerUserId(e.target.value);}} data-testid="sales-target-owner"><option value="">{t('Whole team','Ομάδα')}</option>{owners.map(owner=><option key={owner.id} value={owner.id}>{owner.name}</option>)}</select></label>}
      <label>{t('Month','Μήνας')}<input type="month" value={month} disabled={busy||exportBusy} onChange={e=>{setData(null);setHistoryPage(1);setMonth(e.target.value);}} data-testid="sales-target-month"/></label>
      <Button type="button" variant="secondary small" disabled={!data||busy||exportBusy} onClick={exportTargets} data-testid="sales-target-export"><Download size={15}/>{exportBusy?t('Preparing…','Προετοιμασία…'):t('Export CSV','Εξαγωγή CSV')}</Button>
    </div></div>
    <div className="sales-target-list">{!data?<p role="status">{t('Loading target progress…','Φόρτωση προόδου στόχου…')}</p>:currencies.map((currency:any)=>{
      const target=(data?.targets||[]).find((row:any)=>row.currency===currency&&(row.owner_user_id||'')===targetOwnerId);
      const actualDetails=data?.actuals_by_currency?.[currency]||{};
      const actual=actualDetails.net_collected_minor||0;
      const progress=target?Math.min(100,Math.round(actual*100/target.target_minor)):0;
      return <article key={currency} data-testid={`sales-target-${currency}`}><div className="sales-target-heading"><strong>{currency}</strong><span>{target?`${money(actual,currency,language)} / ${money(target.target_minor,currency,language)}`:money(actual,currency,language)}</span></div>{target&&<div className="sales-target-track"><span style={{width:`${progress}%`}}/></div>}<small>{target?`${progress}% ${t('of monthly target','του μηνιαίου στόχου')}`:t('No target set for this currency','Δεν έχει οριστεί στόχος για αυτό το νόμισμα')}</small><small data-testid={`sales-target-kpis-${currency}`}>{actualDetails.verified_order_count||0} {t('verified orders','παραγγελίες με επαληθευμένη πληρωμή')} · {actualDetails.units_sold||0} {t('units','τεμάχια')} · {t('average order value · gross merchandise before tax, shipping and refunds','μέση αξία παραγγελίας · μικτό εμπόρευμα πριν από φόρους, αποστολή και επιστροφές')}<HelpHint title={t('Gross merchandise','Μικτή αξία εμπορευμάτων')} content={businessHint('sales_average_merchandise',language)}/>: {money(actualDetails.average_gross_merchandise_minor||0,currency,language)}</small></article>;
    })}{data&&!data.targets?.length&&!Object.keys(data.actuals_by_currency||{}).length&&<p className="sales-actuals-empty">{t('No collections or targets for this month yet.','Δεν υπάρχουν ακόμη εισπράξεις ή στόχοι για αυτόν τον μήνα.')}</p>}</div>
    {data?.customer_counts&&<section className="sales-customer-counts" data-testid="sales-target-customer-counts"><div><h3>{t('New and returning customers','Νέοι και επαναλαμβανόμενοι πελάτες')}</h3><p>{t('Unique customers in this report scope, classified by their first recorded provider-verified Shop payment. Aggregate counts only.','Μοναδικοί πελάτες σε αυτό το εύρος αναφοράς, με βάση την πρώτη καταγεγραμμένη επαληθευμένη πληρωμή καταστήματος. Μόνο συγκεντρωτικά σύνολα.')}</p></div><article><strong>{data.customer_counts.new_customer_count}</strong><span>{t('New customers','Νέοι πελάτες')}</span></article><article><strong>{data.customer_counts.returning_customer_count}</strong><span>{t('Returning customers','Επαναλαμβανόμενοι πελάτες')}</span></article></section>}
    <section className="sales-target-history" data-testid="sales-target-history">
      <Button type="button" variant="secondary small" aria-expanded={historyOpen} data-testid="sales-target-history-toggle" onClick={()=>setHistoryOpen(value=>!value)}>{historyOpen?<ChevronUp size={15}/>:<ChevronDown size={15}/>} {t('Attributed order history','Ιστορικό αποδομένων παραγγελιών')}</Button>
      {historyOpen&&<div className="sales-target-history-content">
        {!historyData?<p role="status">{t('Loading sales history…','Φόρτωση ιστορικού πωλήσεων…')}</p>:historyData.items?.length?<><div className="table-wrap"><table><thead><tr><th>{t('Order','Παραγγελία')}</th><th>{t('Paid date','Ημερομηνία πληρωμής')}</th><th>{t('Payment status','Κατάσταση πληρωμής')}</th>{canManage&&canAssign&&!ownerUserId&&<th>{t('Sales owner','Υπεύθυνος πωλήσεων')}</th>}<th>{t('Currency','Νόμισμα')}</th><th>{t('Gross merchandise','Μικτό εμπόρευμα')}</th><th>{t('Refunds','Επιστροφές')}</th><th>{t('Net collected','Καθαρές εισπράξεις')}</th></tr></thead><tbody>{historyData.items.map((row:any)=><tr key={row.id} data-testid={`sales-target-history-${row.id}`}><td>{row.order_no||row.id.slice(0,8)}</td><td><DateText value={row.verified_at||row.created_at}/></td><td>{row.payment_status}</td>{canManage&&canAssign&&!ownerUserId&&<td>{owners.find(owner=>owner.id===row.owner_user_id)?.name||row.owner_user_id||'—'}</td>}<td>{row.currency}</td><td>{money(row.gross_merchandise_minor,row.currency,language)}</td><td>{money(row.provider_refunded_minor,row.currency,language)}</td><td><strong>{money(row.net_collected_minor,row.currency,language)}</strong></td></tr>)}</tbody></table></div><div className="shop-pagination"><span>{t('Orders','Παραγγελίες')}: {historyData.total} · {t('Page','Σελίδα')} {historyData.page} / {Math.max(1,Math.ceil(historyData.total/historyData.page_size))}</span><Button type="button" variant="secondary small" disabled={historyData.page<=1} onClick={()=>setHistoryPage(value=>value-1)}>{t('Previous','Προηγούμενη')}</Button><Button type="button" variant="secondary small" disabled={historyData.page*historyData.page_size>=historyData.total} onClick={()=>setHistoryPage(value=>value+1)}>{t('Next','Επόμενη')}</Button></div></>:<p className="sales-actuals-empty">{t('No attributed Shop orders for this month.','Δεν υπάρχουν αποδομένες παραγγελίες καταστήματος για αυτόν τον μήνα.')}</p>}
      </div>}
    </section>
    {canManage&&<form className="sales-target-form" onSubmit={save}>
      <Field label={t('Currency','Νόμισμα')}><select value={targetCurrency} onChange={e=>setTargetCurrency(e.target.value)} data-testid="sales-target-currency">{currencies.map((currency:any)=><option key={currency} value={currency}>{currency}</option>)}</select></Field>
      <Field label={t('Target amount','Ποσό στόχου')}><EuroInput required minMinor={1} currency={targetCurrency} value={targetMinor} onMinor={setTargetMinor} data-testid="sales-target-amount"/></Field>
      <Button disabled={busy||!data} data-testid="sales-target-save">{busy?t('Saving…','Αποθήκευση…'):t('Save monthly target','Αποθήκευση μηνιαίου στόχου')}</Button>
    </form>}
  </section>;
}
