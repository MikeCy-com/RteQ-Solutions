import React, {useState} from 'react';
import {Download} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button, Field} from '../Elements';
import {money} from '../customer360/FinancePanel';
import {salesTargetExportFilename,salesTargetExportUrl} from './salesTargetExport';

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
  const [targetCurrency, setTargetCurrency] = useState(defaultCurrency);
  const [targetAmount, setTargetAmount] = useState('');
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
  useResourceEffect(()=>{if(canManage&&canAssign)api('/sales/owners').then(setOwners).catch(error);},[canManage,canAssign]);

  if(!canView)return null;
  const currencies=Array.from(new Set([defaultCurrency,...(data?.targets||[]).map((row:any)=>row.currency),...Object.keys(data?.actuals_by_currency||{})])).sort();
  const targetOwnerId=data?.owner_user_id||ownerUserId||'';
  const save=async(e:React.FormEvent<HTMLFormElement>)=>{
    e.preventDefault();
    const target_minor=Math.round(Number(targetAmount)*100);
    if(!Number.isFinite(target_minor)||target_minor<1)return;
    const current=(data?.targets||[]).find((row:any)=>row.currency===targetCurrency&&(row.owner_user_id||'')===targetOwnerId);
    setBusy(true);
    try{
      await api(`/sales/targets/${month}/${targetCurrency}`,'PUT',{
        target_minor,revision:current?.revision||0,owner_user_id:ownerUserId||null,
      });
      setTargetAmount('');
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
      {canManage&&canAssign&&<label>{t('Target owner','Υπεύθυνος στόχου')}<select value={ownerUserId} disabled={busy} onChange={e=>{setData(null);setOwnerUserId(e.target.value);}} data-testid="sales-target-owner"><option value="">{t('Whole team','Ομάδα')}</option>{owners.map(owner=><option key={owner.id} value={owner.id}>{owner.name}</option>)}</select></label>}
      <label>{t('Month','Μήνας')}<input type="month" value={month} disabled={busy} onChange={e=>{setData(null);setMonth(e.target.value);}} data-testid="sales-target-month"/></label>
      <Button type="button" variant="secondary small" disabled={!data||busy||exportBusy} onClick={exportTargets} data-testid="sales-target-export"><Download size={15}/>{exportBusy?t('Preparing…','Προετοιμασία…'):t('Export CSV','Εξαγωγή CSV')}</Button>
    </div></div>
    <div className="sales-target-list">{!data?<p role="status">{t('Loading target progress…','Φόρτωση προόδου στόχου…')}</p>:currencies.map((currency:any)=>{
      const target=(data?.targets||[]).find((row:any)=>row.currency===currency&&(row.owner_user_id||'')===targetOwnerId);
      const actual=data?.actuals_by_currency?.[currency]?.net_collected_minor||0;
      const progress=target?Math.min(100,Math.round(actual*100/target.target_minor)):0;
      return <article key={currency} data-testid={`sales-target-${currency}`}><div className="sales-target-heading"><strong>{currency}</strong><span>{target?`${money(actual,currency,language)} / ${money(target.target_minor,currency,language)}`:money(actual,currency,language)}</span></div>{target&&<div className="sales-target-track"><span style={{width:`${progress}%`}}/></div>}<small>{target?`${progress}% ${t('of monthly target','του μηνιαίου στόχου')}`:t('No target set for this currency','Δεν έχει οριστεί στόχος για αυτό το νόμισμα')}</small></article>;
    })}{data&&!data.targets?.length&&!Object.keys(data.actuals_by_currency||{}).length&&<p className="sales-actuals-empty">{t('No collections or targets for this month yet.','Δεν υπάρχουν ακόμη εισπράξεις ή στόχοι για αυτόν τον μήνα.')}</p>}</div>
    {canManage&&<form className="sales-target-form" onSubmit={save}>
      <Field label={t('Currency','Νόμισμα')}><select value={targetCurrency} onChange={e=>setTargetCurrency(e.target.value)} data-testid="sales-target-currency">{currencies.map((currency:any)=><option key={currency} value={currency}>{currency}</option>)}</select></Field>
      <Field label={t('Target amount','Ποσό στόχου')}><input type="number" required min="0.01" step="0.01" value={targetAmount} onChange={e=>setTargetAmount(e.target.value)} data-testid="sales-target-amount"/></Field>
      <Button disabled={busy||!data} data-testid="sales-target-save">{busy?t('Saving…','Αποθήκευση…'):t('Save monthly target','Αποθήκευση μηνιαίου στόχου')}</Button>
    </form>}
  </section>;
}
