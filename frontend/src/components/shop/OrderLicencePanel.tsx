import React,{useCallback,useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../../api';
import {useApp} from '../../context';
import {Button,Field,Notice} from '../Elements';

export default function OrderLicencePanel({order,onChanged}:{order:any;onChanged:(patch:any)=>void}){
 const {language,error,user}=useApp(),el=language==='el';
 const t=(en:string,gr:string)=>el?gr:en;
 const [data,setData]=useState<any>(null),[grantKey,setGrantKey]=useState(''),[correcting,setCorrecting]=useState(false),[tool,setTool]=useState(''),[renew,setRenew]=useState(''),[reference,setReference]=useState(''),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[problem,setProblem]=useState('');
 const path='/shop/management/orders/'+encodeURIComponent(order.id)+'/license-grants';
 const load=useCallback(()=>api(path).then(d=>{setData(d);return d;}).catch((e:any)=>{setProblem(e.message);return null;}),[path]);
 useEffect(()=>{setData(null);setGrantKey('');setCorrecting(false);setTool('');setRenew('');setReference('');setReason('');setProblem('');void load();},[load]);
 const grants=data?.license_grants||[],receipts=data?.license_fulfilments||[];
 const selected=grants.find((g:any)=>g.key===grantKey);
 const eligible=(data?.eligible_tools||[]).filter((row:any)=>selected?.eligible_product_ids?.includes(row.product_id));
 if(problem)return <Notice>{problem}</Notice>;
 if(!grants.length)return null;
 return <section data-testid="shop-order-license-grants" className="shop-licence-fulfilment">
  <h3>{t('Purchased licence coverage','Αγορασμένες άδειες')}</h3>
  {data.license_auto_review_required&&<Notice>{t('Automatic activation requires operator review.','Η αυτόματη ενεργοποίηση απαιτεί έλεγχο.')}</Notice>}
  <div className="sales-quote-item-list">{grants.map((grant:any)=>{const done=receipts.find((r:any)=>r.grant_key===grant.key);const correction=(data.license_refund_corrections||[]).find((r:any)=>r.grant_key===grant.key);return <div key={grant.key}><strong>{grant.name}</strong><small>{grant.kind} · {grant.duration_days} {t('days','ημέρες')} · {grant.requires_tool?t('Tool-specific','Συγκεκριμένο εργαλείο'):t('Customer coverage','Κάλυψη πελάτη')}</small>{done?<span>{correction?t('Coverage corrected','Διορθώθηκε η κάλυψη'):t('Activated','Ενεργοποιήθηκε')} · {correction?correction.status:done.ends_at?.slice(0,10)} <Link to={'/workspace/customers/'+encodeURIComponent(data.customer_id)}>Customer360</Link>{!correction&&data.payment_status==='refunded'&&user.permissions.includes('shop.licenses.revoke')&&<Button type="button" variant="secondary small" disabled={busy} onClick={()=>{setCorrecting(true);setGrantKey(grant.key);setReference('');setReason('');}}>{t('Review refund correction','Έλεγχος διόρθωσης επιστροφής')}</Button>}</span>:<Button type="button" variant="secondary small" disabled={data.payment_status!=='paid'||busy} onClick={()=>{setCorrecting(false);setGrantKey(grant.key);setTool('');setRenew('');setReference('');setReason('');}}>{t('Review activation','Έλεγχος ενεργοποίησης')}</Button>}</div>})}</div>
  {selected&&<form onSubmit={async e=>{e.preventDefault();if(busy)return;setBusy(true);try{
   if(correcting)await api(path+'/refund-correction','POST',{grant_key:grantKey,activation_reference:reference.trim(),reason:reason.trim()});
   else await api(path+'/fulfil','POST',{grant_key:grantKey,tool_id:tool||null,renew_license_id:renew.trim()||null,activation_reference:reference.trim(),reason:reason.trim()});
   setGrantKey('');const refreshed=await load();if(refreshed)onChanged({license_fulfilment_status:refreshed.license_fulfilment_status,license_fulfilments:refreshed.license_fulfilments});
  }catch(e){error(e);}finally{setBusy(false);}}}>
   {correcting?<Notice>{t('Confirm completed vendor cancellation or restoration of prior coverage. Only fully refunded and credited orders with unchanged licence records qualify.','Επιβεβαιώστε την ακύρωση παρόχου ή αποκατάσταση προηγούμενης κάλυψης. Απαιτείται πλήρης επιστροφή και πιστωτικό.')}</Notice>:<Notice>{t('Confirm the real provider activation or approved internal coverage before granting access. An existing license can only be renewed if its definition and tool match.','Επιβεβαιώστε την πραγματική ενεργοποίηση παρόχου ή την εγκεκριμένη εσωτερική κάλυψη. Η ανανέωση απαιτεί αντίστοιχη άδεια και εργαλείο.')}</Notice>}
   {!correcting&&selected.requires_tool&&<Field label={t('Compatible purchased tool','Συμβατό αγορασμένο εργαλείο')}><select required value={tool} onChange={e=>setTool(e.target.value)}><option value="">{t('Select tool','Επιλέξτε εργαλείο')}</option>{eligible.map((row:any)=><option key={row.id} value={row.id}>{row.name} · {row.serial_number}</option>)}</select></Field>}
   {!correcting&&<Field label={t('Existing licence ID (renewal only)','ID υπάρχουσας άδειας (μόνο ανανέωση)')}><input maxLength={128} value={renew} onChange={e=>setRenew(e.target.value)}/></Field>}
   <Field label={t('Activation / approval reference','Αναφορά ενεργοποίησης / έγκρισης')}><input required maxLength={200} value={reference} onChange={e=>setReference(e.target.value)}/></Field>
   <Field label={t('Reason','Αιτιολογία')}><textarea required minLength={5} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
   <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setGrantKey('')}>{t('Cancel','Ακύρωση')}</Button><Button disabled={busy||!reference.trim()||reason.trim().length<5||(!correcting&&selected.requires_tool&&!tool)||(correcting&&reference.trim().length<5)}>{correcting?t('Confirm correction','Επιβεβαίωση διόρθωσης'):t('Confirm fulfilment','Επιβεβαίωση ενεργοποίησης')}</Button></div>
  </form>}
 </section>;
}
