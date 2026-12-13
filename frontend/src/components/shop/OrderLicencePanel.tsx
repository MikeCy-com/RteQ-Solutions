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
 const [toolLabel,setToolLabel]=useState('');
 const [search,setSearch]=useState(''),[retry,setRetry]=useState(0);
 const [choices,setChoices]=useState<any>(null),[failed,setFailed]=useState(false);
 const query=selected?.requires_tool&&!tool?search.trim():'';
 const choiceKey=JSON.stringify([path,grantKey,tool,query,retry]);
 useEffect(()=>{
  setChoices(null);setFailed(false);
  if(!grantKey||correcting)return;
  let live=true;
  const params=new URLSearchParams({grant_key:grantKey});
  if(tool)params.set('tool_id',tool);
  if(query)params.set('q',query);
  const timer=window.setTimeout(()=>api(path+'/options?'+params).then(result=>{
   if(live)setChoices({key:choiceKey,...result});
  }).catch(()=>{if(live)setFailed(true);}),query?250:0);
  return()=>{live=false;window.clearTimeout(timer);};
 },[path,grantKey,correcting,query,tool,choiceKey]);
 const options=choices?.key===choiceKey?choices:null;
 const ready=correcting||Boolean(options?.renewals&&(!selected?.requires_tool||tool)
  &&(renew?options.renewals.some((row:any)=>row.id===renew):!options.requires_renewal));
 const chooseTool=(id:string)=>{const row=options?.tools?.find((item:any)=>item.id===id);setToolLabel(row?[row.name,row.serial_number||row.id].filter(Boolean).join(' · '):'');setTool(id);setRenew('');setReference('');setReason('');};
 const reviewing=data?.license_auto_review_required&&data?.payment_status==='paid'&&data?.license_fulfilment_status!=='completed';
 if(problem)return <><Notice>{problem}</Notice><Button type="button" onClick={()=>{setProblem('');void load();}}>{t('Retry','Επανάληψη')}</Button></>;
 if(!grants.length)return null;
 return <section data-testid="shop-order-license-grants" className="shop-licence-fulfilment">
  <h3>{t('Purchased licence coverage','Αγορασμένες άδειες')}</h3>
  {reviewing&&<Notice>{t('Automatic activation requires operator review.','Η αυτόματη ενεργοποίηση απαιτεί έλεγχο.')}</Notice>}
  <div className="sales-quote-item-list">{grants.map((grant:any)=>{const done=receipts.find((r:any)=>r.grant_key===grant.key);const correction=(data.license_refund_corrections||[]).find((r:any)=>r.grant_key===grant.key);return <div key={grant.key}><strong>{grant.name}</strong><small>{grant.kind} · {grant.duration_days} {t('days','ημέρες')} · {grant.requires_tool?t('Tool-specific','Συγκεκριμένο εργαλείο'):t('Customer coverage','Κάλυψη πελάτη')}</small>{done?<span>{correction?t('Coverage corrected','Διορθώθηκε η κάλυψη'):t('Activated','Ενεργοποιήθηκε')} · {correction?correction.status:done.ends_at?.slice(0,10)} <Link to={'/workspace/customers/'+encodeURIComponent(data.customer_id)}>Customer360</Link>{!correction&&data.payment_status==='refunded'&&user.permissions.includes('shop.licenses.revoke')&&<Button type="button" variant="secondary small" disabled={busy} onClick={()=>{setCorrecting(true);setGrantKey(grant.key);setReference('');setReason('');}}>{t('Review refund correction','Έλεγχος διόρθωσης επιστροφής')}</Button>}</span>:<Button type="button" variant="secondary small" disabled={data.payment_status!=='paid'||busy} onClick={()=>{setCorrecting(false);setSearch('');setGrantKey(grant.key);setTool('');setRenew('');setReference('');setReason('');}}>{t('Review activation','Έλεγχος ενεργοποίησης')}</Button>}</div>})}</div>
  {selected&&<form onSubmit={async e=>{e.preventDefault();if(busy||!ready)return;setBusy(true);try{
   if(correcting)await api(path+'/refund-correction','POST',{grant_key:grantKey,activation_reference:reference.trim(),reason:reason.trim()});
   else await api(path+'/fulfil','POST',{grant_key:grantKey,tool_id:tool||null,renew_license_id:renew.trim()||null,activation_reference:reference.trim(),reason:reason.trim()});
   setGrantKey('');const refreshed=await load();if(refreshed)onChanged({fulfilment_status:refreshed.fulfilment_status??order.fulfilment_status,license_fulfilment_status:refreshed.license_fulfilment_status,license_fulfilments:refreshed.license_fulfilments});
  }catch(e){error(e);}finally{setBusy(false);}}}>
   {correcting?<Notice>{t('Confirm completed vendor cancellation or restoration of prior coverage. Only fully refunded and credited orders with unchanged licence records qualify.','Επιβεβαιώστε την ακύρωση παρόχου ή αποκατάσταση προηγούμενης κάλυψης. Απαιτείται πλήρης επιστροφή και πιστωτικό.')}</Notice>:<Notice>{t('Confirm the real provider activation or approved internal coverage before granting access. An existing license can only be renewed if its definition and tool match.','Επιβεβαιώστε την πραγματική ενεργοποίηση παρόχου ή την εγκεκριμένη εσωτερική κάλυψη. Η ανανέωση απαιτεί αντίστοιχη άδεια και εργαλείο.')}</Notice>}
   {!correcting&&selected.requires_tool&&(!tool?<div>
    <Field label={t('Find a compatible device by name or serial number','Αναζήτηση συμβατής συσκευής με όνομα ή σειριακό αριθμό')}>
     <input type="search" maxLength={100} value={search} disabled={busy} onChange={event=>setSearch(event.target.value)} onKeyDown={event=>{if(event.key==='Enter')event.preventDefault();}}/>
    </Field>
    {options?.tools&&<Field label={t('Compatible purchased tool','Συμβατό αγορασμένο εργαλείο')}>
     <select required disabled={busy} value="" data-testid="activation-tool" onChange={event=>chooseTool(event.target.value)}>
      <option value="">{t('Select tool','Επιλέξτε εργαλείο')}</option>
      {options.tools.map((row:any)=><option key={row.id} value={row.id}>{row.name} · {row.serial_number||row.id}</option>)}
     </select>
    </Field>}
    {options?.tools?.length===0&&<Notice>{t('No active compatible device found. Check registration and ownership.','Δεν βρέθηκε ενεργή συμβατή συσκευή. Ελέγξτε την καταχώριση και τον κάτοχο.')}</Notice>}
    {options?.more&&<small>{t('Showing 50 devices. Refine the search.','Εμφανίζονται 50 συσκευές. Περιορίστε την αναζήτηση.')}</small>}
   </div>:<p>{t('Device','Συσκευή')} · {toolLabel} <Button type="button" variant="secondary small" disabled={busy} onClick={()=>chooseTool('')}>{t('Change device','Αλλαγή συσκευής')}</Button></p>)}
   {!correcting&&!options&&(failed?<Button type="button" variant="secondary" onClick={()=>setRetry(value=>value+1)}>{t('Could not load choices. Retry','Αποτυχία φόρτωσης. Επανάληψη')}</Button>:<p role="status">{t('Checking eligibility…','Έλεγχος συμβατότητας…')}</p>)}
   {!correcting&&options?.renewals&&(options.requires_renewal&&!options.renewals.length?
    <Notice>{t('Existing coverage requires manual review. A new licence would overlap.','Η υπάρχουσα κάλυψη απαιτεί έλεγχο. Μια νέα άδεια θα επικαλυπτόταν.')}</Notice>:
    <Field label={t('New licence or renewal','Νέα άδεια ή ανανέωση')}>
     <select data-testid="activation-renewal" disabled={busy} required={options.requires_renewal} value={renew}
      onChange={event=>{setRenew(event.target.value);setReference('');setReason('');}}>
      <option value="">{options.requires_renewal?t('Select an existing licence','Επιλέξτε υπάρχουσα άδεια'):t('Issue new licence','Έκδοση νέας άδειας')}</option>
      {options.renewals.map((row:any)=><option key={row.id} value={row.id}>{t('Renew','Ανανέωση')} · {row.id} · {row.ends_at.slice(0,10)}</option>)}
     </select>
     {options.more&&<small>{t('Showing the 50 most recent matches.','Εμφανίζονται οι 50 πιο πρόσφατες αντιστοιχίες.')}</small>}
    </Field>)}
   <Field label={t('Activation / approval reference','Αναφορά ενεργοποίησης / έγκρισης')}><input required maxLength={200} value={reference} onChange={e=>setReference(e.target.value)}/></Field>
   <Field label={t('Reason','Αιτιολογία')}><textarea required minLength={5} maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
   <div className="form-actions"><Button type="button" variant="secondary" disabled={busy} onClick={()=>setGrantKey('')}>{t('Cancel','Ακύρωση')}</Button><Button disabled={busy||!ready||!reference.trim()||reason.trim().length<5||(!correcting&&selected.requires_tool&&!tool)||(correcting&&reference.trim().length<5)}>{correcting?t('Confirm correction','Επιβεβαίωση διόρθωσης'):t('Confirm fulfilment','Επιβεβαίωση ενεργοποίησης')}</Button></div>
  </form>}
 </section>;
}
