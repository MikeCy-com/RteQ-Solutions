import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {useResourceEffect} from '../hooks';
import {Plus,Wallet as WalletIcon,ShieldCheck,RefreshCw,ArrowUpRight} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {PageHeading,Button,Field,FormActions,Modal,Notice,Empty,Badge,DateText,Stat,Tabs} from '../components/Elements';
import LoyaltyPoints from '../components/LoyaltyPoints';

export default function WalletPage(){
 const{t,user,error,language}=useApp(),el=language==='el';
 const[d,setD]=useState<any>(null),[open,setOpen]=useState(false),[busy,setBusy]=useState(false);
 const[f,setF]=useState({amount_tokens:100,method:'bank',reference:''});
 const cid=user.customer_ids?.[0];
 const load=()=>cid&&api(`/wallet/${encodeURIComponent(cid)}`).then(setD).catch(error);
 useResourceEffect(()=>{load();},[cid]);
 const request=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);
  try{
   await api('/funding','POST',f);
   setOpen(false);setF({amount_tokens:100,method:'bank',reference:''});
   await load();
   toast.success(el?'Το αίτημα καταχωρήθηκε για έλεγχο.':'Token funding request submitted for verification.');
  }catch(e){error(e);}
  finally{setBusy(false);}
 };
 return <>
  <PageHeading title={t('wallet')} subtitle={t('wallet_subtitle')} action={cid&&<Button data-testid="request-funding" onClick={()=>setOpen(true)}><Plus size={17}/>{el?'Αίτημα φόρτισης μονάδων':'Request token funding'}</Button>}/>
  <Notice>{el?'Οι μονάδες RTEQ δεν είναι μετρητά. Η φόρτιση παραμένει σε εκκρεμότητα μέχρι έλεγχο πληρωμής από το οικονομικό τμήμα. Δεν γίνεται αυτόματη αγορά ή χρέωση κάρτας από αυτή τη σελίδα.':'RTEQ tokens are service credits, not cash. Funding is pending until Finance verifies payment. This page does not charge a card or instantly purchase tokens.'}</Notice>
  <div className="wallet-overview">
   <div className="wallet-balance"><div><WalletIcon size={25}/><span>{t('available')}</span></div><strong data-testid="wallet-available">{d?.available??0}<small>{t('tokens')}</small></strong><span className="wallet-brand">RTEQ</span></div>
   <Stat label={t('reserved')} value={d?.reserved??0} icon="files" detail={t('tokens')}/>
  </div>
  <div className="wallet-token-explainer" role="note">
   <span><ShieldCheck size={18}/>{el?'Διαθέσιμες μονάδες για νέα αιτήματα':'Available tokens can be used for new orders'}</span>
   <span><RefreshCw size={18}/>{el?'Δεσμευμένες μονάδες μέχρι παράδοση/έγκριση':'Reserved tokens wait for delivery and approval'}</span>
  </div>
  <section className="workspace-section">
   <div className="section-header"><h2>{t('ledger')}</h2><ShieldCheck size={19}/></div>
   {d?.entries?.length?<div className="table-wrap"><table><thead><tr>{['date','category','amount','reference'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>
    {d.entries.map((e:any)=><tr key={e.id} data-testid={`ledger-entry-${e.id}`}>
     <td><DateText value={e.created_at}/></td><td>{e.type}</td><td>{e.amount_tokens} {t('tokens')}</td>
     <td>{e.reference_id||'—'}</td>
    </tr>)}
   </tbody></table></div>:<Empty/>}
  </section>
  <section className="workspace-section">
   <div className="section-header"><h2>{t('funding_requests')}</h2></div>
   {d?.funding_requests?.length?<div className="table-wrap"><table><thead><tr>{['date','amount','payment_method','reference','status'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{d.funding_requests.map((r:any)=><tr key={r.id} data-testid={`funding-${r.id}`}>
    <td><DateText value={r.created_at}/></td><td>{r.amount_tokens} {t('tokens')}</td><td>{t(r.method)}</td><td>{r.reference}</td><td><Badge value={r.status}/></td>
   </tr>)}</tbody></table></div>:<Empty/>}
  </section>
  <section className="workspace-section" data-testid="wallet-refund-history">
   <div className="section-header"><h2>{el?'Επιστροφές μονάδων':'Token refund requests'}</h2></div>
   <p className="muted">{el?'Επιστροφές μονάδων για παραδομένα αρχεία. Τα εγκεκριμένα ποσά επιστρέφουν στο διαθέσιμο υπόλοιπο — δεν αποτελούν χρηματική επιστροφή.':'Token refunds for delivered file orders. Approved requests return credits to your available balance; they are not cash or card refunds.'}</p>
   {d?.refund_requests?.length?<div className="table-wrap"><table><thead><tr><th>{t('date')}</th><th>{t('reference')}</th><th>{t('amount')}</th><th>{t('status')}</th></tr></thead><tbody>{d.refund_requests.map((r:any)=><tr key={r.id} data-testid={`wallet-refund-${r.id}`}>
    <td><DateText value={r.created_at}/></td>
    <td>{r.order_id?<Link className="text-link" to={`/portal/files/${encodeURIComponent(r.order_id)}`}>{el?'Άνοιγμα παραγγελίας':'View file order'} <ArrowUpRight size={13}/></Link>:'—'}</td>
    <td>{r.amount_tokens} {t('tokens')}</td><td><Badge value={r.status}/></td>
   </tr>)}</tbody></table></div>:<p className="muted">{el?'Δεν υπάρχουν αιτήματα επιστροφής μονάδων.':'No token refund requests yet.'}</p>}
  </section>
  {cid&&<LoyaltyPoints customerId={cid}/>}
  <Modal open={open} onClose={()=>setOpen(false)} title={el?'Αίτημα φόρτισης μονάδων':'Request token funding'}>
   <form onSubmit={request}>
    <Notice>{el?'Το αίτημα δεν χρεώνει κάρτα ούτε προσθέτει μονάδες αμέσως. Δηλώστε την πραγματική μέθοδο και τον κωδικό πληρωμής για έλεγχο.':'This request does not charge a card or add tokens immediately. Supply the actual payment method and reference for Finance verification.'}</Notice>
    <Field label={el?'Ποσότητα μονάδων':'Number of tokens'}><input data-testid="funding-amount" type="number" min={1} max={100000} required value={f.amount_tokens} onChange={e=>setF({...f,amount_tokens:Number(e.target.value)})}/></Field>
    <Field label={t('payment_method')}><select data-testid="funding-method" value={f.method} onChange={e=>setF({...f,method:e.target.value})}>{['bank','cash'].map(k=><option value={k} key={k}>{t(k)}</option>)}</select></Field>
    <Field label={t('reference')}><input data-testid="funding-reference" required minLength={3} maxLength={160} value={f.reference} onChange={e=>setF({...f,reference:e.target.value})}/></Field>
    <Notice>{t('pending_verification')}</Notice>
    <FormActions busy={busy} onClose={()=>setOpen(false)}/>
   </form>
  </Modal>
 </>;
}
export const Accounting=({portal=false}:{portal?:boolean})=>{const{t,error}=useApp();const[tab,setTab]=useState('invoices'),[rows,setRows]=useState<any[]>([]);useResourceEffect(()=>{api(tab==='invoices'?'/finance/invoices':'/finance/funding').then(setRows).catch(error);},[tab]);return <><PageHeading title={t(portal?'invoices':'accounting')} subtitle={t('accounting_subtitle')}/>{!portal&&<><div className="stats-grid"><Stat label={t('invoices')} value={tab==='invoices'?rows.length:'—'} icon="receipt"/><Stat label={t('funding_requests')} value={tab==='funding_requests'?rows.filter(r=>r.status==='pending').length:'—'} icon="wallet"/></div><Tabs items={['invoices','funding_requests'].map(k=>({id:k,label:t(k)}))} value={tab} onChange={setTab}/></>}<Notice>{t('financial_gate')}</Notice>{rows.length?<div className="table-wrap"><table><thead><tr>{['reference','customer','amount','status','date'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} data-testid={`accounting-row-${r.id}`}><td>{r.invoice_no||r.reference}</td><td>{r.customer_name||r.customer_id}</td><td>{r.amount_tokens||r.total_minor||0}</td><td><Badge value={r.status}/></td><td><DateText value={r.created_at}/></td></tr>)}</tbody></table></div>:<Empty/>}</>;};
