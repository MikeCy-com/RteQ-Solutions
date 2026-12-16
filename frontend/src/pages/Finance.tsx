import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {useResourceEffect} from '../hooks';
import {Plus,Wallet as WalletIcon,ShieldCheck,RefreshCw,ArrowUpRight} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {PageHeading,Button,Field,FormActions,Modal,Notice,Empty,Badge,DateText,Stat,Tabs} from '../components/Elements';
import HelpHint from '../components/HelpHint';
import {businessHint} from '../business-hints';
import '../portal-commerce.css';
import LoyaltyPoints from '../components/LoyaltyPoints';

export default function WalletPage(){
 const{t,user,error,language}=useApp(),el=language==='el';
 const[d,setD]=useState<any>(null),[open,setOpen]=useState(false),[busy,setBusy]=useState(false);
 const[f,setF]=useState({amount_tokens:100,method:'bank',reference:''});
 const [accounts,setAccounts]=useState<any[]|null>(null),[accountError,accountFail]=useState(false),[reloadKey,reloadAccounts]=useState(0);
 useResourceEffect(()=>{
  let live=true;accountFail(false);setAccounts(null);
  api('/portal/wallet-accounts').then(rows=>{if(live)setAccounts(rows);}).catch(()=>{if(live)accountFail(true);});
  return()=>{live=false;};
 },[user.id,reloadKey]);
 const ids:string[]=(accounts||[]).map(row=>row.id);
 const [selected,select]=useState(''),[search,setSearch]=useState(''),[type,filter]=useState(''),[failed,fail]=useState(false),[retry,reload]=useState(0);
 const cid=ids.length===1?ids[0]:ids.includes(selected)?selected:'';
 useResourceEffect(()=>{
  let live=true;setD(null);fail(false);
  if(cid)api('/wallet/'+encodeURIComponent(cid)).then(data=>{if(live)setD(data);}).catch(()=>{if(live)fail(true);});
  return()=>{live=false;};
 },[cid,retry,user.id]);
 const account=accounts?.find(row=>row.id===cid);
 const entries:any[]=d?.entries||[];
 const ledger=entries.filter(row=>(!type||type===row.type)&&[row.reference_id,row.type,row.created_at,row.amount_tokens].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
 const pending=(d?.funding_requests||[]).filter((r:any)=>r.status==='pending');
 const pendingAmount=pending.reduce((sum:number,r:any)=>sum+Number(r.amount_tokens),0);
 const request=async(e:React.FormEvent)=>{
  e.preventDefault();if(!cid||busy||!d||!account?.can_fund)return;setBusy(true);
  try{
   await api('/funding','POST',{...f,customer_id:cid});
   setOpen(false);setF({amount_tokens:100,method:'bank',reference:''});
   reload(x=>x+1);
   toast.success(el?'Το αίτημα καταχωρήθηκε για έλεγχο.':'Token funding request submitted for verification.');
  }catch(e){error(e);}
  finally{setBusy(false);}
 };
 return <>
  <PageHeading title={t('wallet')} subtitle={t('wallet_subtitle')} action={cid&&d&&account?.can_fund&&<Button data-testid="request-funding" onClick={()=>setOpen(true)}><Plus size={17}/>{el?'Αίτημα φόρτισης μονάδων':'Request token funding'}</Button>}/>
  {accountError?<Button onClick={()=>reloadAccounts(n=>n+1)}>{el?'Επανάληψη':'Retry accounts'}</Button>:accounts===null?<p role="status">{t('loading')}</p>:!ids.length?<Notice>{el?'Δεν υπάρχει διαθέσιμο πορτοφόλι.':'No accessible wallet for this account.'}</Notice>:null}
  {ids.length===1&&<h3>{account?.name}</h3>}
  {ids.length>1&&<Field label={el?'Λογαριασμός':'Account'}><select data-testid="wallet-selector" value={selected} disabled={busy||open} onChange={e=>{select(e.target.value);setD(null);setSearch('');filter('');setF({amount_tokens:100,method:'bank',reference:''});}}>
   <option value="">{el?'Επιλογή λογαριασμού':'Choose an account'}</option>{accounts?.map(r=><option key={r.id} value={r.id}>{r.name} · {r.id.slice(-6)}</option>)}
  </select></Field>}
  {!ids.length?null:!cid?<p>{el?'Επιλέξτε συνδεδεμένο λογαριασμό.':'Select a linked account to view its wallet.'}</p>:failed?<Button onClick={()=>reload(v=>v+1)}>{el?'Επανάληψη':'Retry wallet'}</Button>:!d?<p role="status">{t('loading')}</p>:<>
  <Notice>{el?'Οι μονάδες RTEQ δεν είναι μετρητά. Η φόρτιση παραμένει σε εκκρεμότητα μέχρι έλεγχο πληρωμής από το οικονομικό τμήμα. Δεν γίνεται αυτόματη αγορά ή χρέωση κάρτας από αυτή τη σελίδα.':'RTEQ tokens are service credits, not cash. Funding is pending until Finance verifies payment. This page does not charge a card or instantly purchase tokens.'}</Notice>
  <div className="wallet-overview rq-balances">
   <div className="wallet-balance"><div><WalletIcon size={25}/><span>{t('available')}<HelpHint title={t('available')} content={businessHint('wallet_available',language)}/></span></div><strong data-testid="wallet-available">{d?.available??0}<small>{t('tokens')}</small></strong><span className="wallet-brand">RTEQ</span></div>
   <Stat label={t('reserved')} hint={businessHint('wallet_reserved',language)} value={d?.reserved??0} icon="files" detail={t('tokens')}/>
   <Stat label={el?'Φόρτιση σε αναμονή':'Funding pending'} hint={businessHint('wallet_pending',language)} value={pendingAmount} icon="wallet" detail={pending.length+' · '+(el?'Για έλεγχο':'Awaiting verification')}/>
  </div>
  <div className="wallet-token-explainer" role="note">
   <span><ShieldCheck size={18}/>{el?'Διαθέσιμες μονάδες για νέα αιτήματα':'Available tokens can be used for new orders'}</span>
   <span><RefreshCw size={18}/>{el?'Δεσμευμένες μονάδες μέχρι παράδοση/έγκριση':'Reserved tokens wait for delivery and approval'}</span>
  </div>
  <section className="workspace-section">
   <div className="section-header"><h2>{t('ledger')}</h2><ShieldCheck size={19}/></div>
   <div className="rq-fields rq-filter">
    <input type="search" aria-label={el?'Αναζήτηση κινήσεων':'Search ledger'} placeholder={el?'Αναφορά, ποσό ή ημερομηνία':'Reference, amount or date'} value={search} onChange={e=>setSearch(e.target.value)}/>
    <select aria-label={t('category')} value={type} onChange={e=>filter(e.target.value)}><option value="">{el?'Όλες οι κατηγορίες':'All categories'}</option>
     {Array.from(new Set(entries.map(row=>String(row.type)))).map(value=><option key={value} value={value}>{value.replaceAll('_',' ')}</option>)}
    </select>
   </div>
   {ledger.length?<div className="table-wrap"><table><thead><tr>{['date','category','amount','reference'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>
    {ledger.map((e:any)=><tr key={e.id} data-testid={`ledger-entry-${e.id}`}>
     <td><DateText value={e.created_at}/></td><td>{String(e.type).replaceAll('_',' ')}</td><td>{e.amount_tokens} {t('tokens')}</td>
     <td>{e.reference_id||'—'}</td>
    </tr>)}
   </tbody></table></div>:<Empty/>}
  </section>
  <section className="workspace-section">
   <div className="section-header"><h2>{t('funding_requests')}</h2></div>
   {d?.funding_requests?.length?<div className="table-wrap"><table><thead><tr>{['date','amount','payment_method','reference','status'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{d.funding_requests.map((r:any)=><tr key={r.id} data-testid={`funding-${r.id}`}>
    <td><DateText value={r.created_at}/></td><td>{r.amount_tokens} {t('tokens')}</td><td>{typeof r.method==='string'&&r.method?t(r.method):'—'}</td><td>{r.reference||'—'}</td><td><Badge value={r.status}/></td>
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
  </>}
 </>;
}
export const Accounting=({portal=false}:{portal?:boolean})=>{const{t,error}=useApp();const[tab,setTab]=useState('invoices'),[rows,setRows]=useState<any[]>([]);useResourceEffect(()=>{api(tab==='invoices'?'/finance/invoices':'/finance/funding').then(setRows).catch(error);},[tab]);return <><PageHeading title={t(portal?'invoices':'accounting')} subtitle={t('accounting_subtitle')}/>{!portal&&<><div className="stats-grid"><Stat label={t('invoices')} value={tab==='invoices'?rows.length:'—'} icon="receipt"/><Stat label={t('funding_requests')} value={tab==='funding_requests'?rows.filter(r=>r.status==='pending').length:'—'} icon="wallet"/></div><Tabs items={['invoices','funding_requests'].map(k=>({id:k,label:t(k)}))} value={tab} onChange={setTab}/></>}<Notice>{t('financial_gate')}</Notice>{rows.length?<div className="table-wrap"><table><thead><tr>{['reference','customer','amount','status','date'].map(k=><th key={k}>{t(k)}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} data-testid={`accounting-row-${r.id}`}><td>{r.invoice_no||r.reference}</td><td>{r.customer_name||r.customer_id}</td><td>{r.amount_tokens||r.total_minor||0}</td><td><Badge value={r.status}/></td><td><DateText value={r.created_at}/></td></tr>)}</tbody></table></div>:<Empty/>}</>;};
