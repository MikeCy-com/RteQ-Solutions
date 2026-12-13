import React,{useState} from 'react';
import {Plus,Download,Trash2,FileText,Wallet,Receipt} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../../context';
import {api,download} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,Modal,FormActions,Badge,DateText} from '../Elements';
import {InlineError} from '../InlineError';
import {Fields,Spec} from './RecordForm';
import {cLabel} from '../../customer360-labels';

const walletSpecs:Spec[]=[{key:'amount_tokens',type:'number',required:true},{key:'payment_source',type:'select',options:['customer_payment','dealer','internal_adjustment','promotional_credit','refund_reversal']},{key:'method',type:'select',options:['bank','cash','card','online','other','not_applicable']},{key:'reference',required:true},{key:'transaction_date',type:'date',required:true},{key:'reason',type:'textarea',required:true},{key:'notes',type:'textarea'},{key:'invoice_decision',type:'select',options:['create','link','existing_payment','skip']}];
const paymentSpecs:Spec[]=[{key:'amount_minor',type:'number',required:true},{key:'currency',required:true},{key:'payment_date',type:'date',required:true},{key:'method',type:'select',options:['bank','cash','card','online','other']},{key:'reference',required:true},{key:'invoice_id',type:'invoice'},{key:'notes',type:'textarea'}];
const lineSpecs:Spec[]=[{key:'description',required:true},{key:'quantity',type:'number',required:true},{key:'unit_price_minor',type:'number',required:true},{key:'discount_minor',type:'number'},{key:'tax_treatment'}];
const newLine=()=>({description:'',quantity:1,unit_price_minor:0,discount_minor:0,tax_treatment:'pending_review'});
export const money=(value:number,currency='EUR',language='en')=>(value/100).toLocaleString(language==='el'?'el-GR':'en-IE',{style:'currency',currency});

function CreditLimit({cid,policy,totals,refresh}:{cid:string;policy:any;totals:any;refresh:()=>void}){
 const {language,user,error}=useApp();
 const tr=(en:string,gr:string)=>language==='el'?gr:en;
 const currencies=Array.from(new Set(['EUR',...Object.keys(totals),...Object.keys(policy.limits)])).filter(key=>/^[A-Z]{3}$/.test(key));
 const [code,setCode]=useState('EUR'),[amount,setAmount]=useState(''),[busy,setBusy]=useState(false);
 const save=async(value:number|null)=>{
  if(busy)return;
  setBusy(true);
  try{
   await api('/customers/'+encodeURIComponent(cid)+'/360/finance/credit-limit','PUT',{currency:code,limit_minor:value,revision:policy.revision});
   toast.success(tr('Credit limit saved','Το όριο αποθηκεύτηκε'));setAmount('');refresh();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 return <section className="c360-record" data-testid="credit-policy">
  <h3>{tr('Dealer and customer credit limits','Πιστωτικά όρια εμπόρων και πελατών')}</h3>
  <p>{tr('Internal monitoring per account. Limits do not grant credit or change checkout.','Εσωτερική παρακολούθηση ανά λογαριασμό. Δεν χορηγείται πίστωση και δεν αλλάζουν οι πληρωμές.')}</p>
  {currencies.map(currency=>{
   const limit=policy.limits[currency],used=totals[currency]?.outstanding_minor||0;
   return <p key={currency}><strong>{currency}</strong> · {tr('Outstanding','Υπόλοιπο')} {money(used,currency,language)} · {limit==null?tr('No limit set','Χωρίς όριο'):
    <><span>{tr('Limit','Όριο')} {money(limit,currency,language)}</span> · <strong role={used>limit?'alert':undefined}>
     {used>limit?tr('Over limit','Υπέρβαση'):tr('Remaining','Διαθέσιμο')} {money(Math.abs(limit-used),currency,language)}</strong></>}</p>;
  })}
  {user.permissions.includes('finance.write')&&<form className="c360-actions" onSubmit={event=>{
   event.preventDefault();
   if(/^\d{1,9}([.,]\d{1,2})?$/.test(amount))void save(Math.round(Number(amount.replace(',','.'))*100));
  }}>
   <select aria-label={tr('Currency','Νόμισμα')} value={code} disabled={busy} onChange={event=>{setCode(event.target.value);setAmount('');}}>
    {currencies.map(key=><option key={key}>{key}</option>)}
   </select>
   <input aria-label={tr('New limit','Νέο όριο')} required inputMode="decimal" pattern="[0-9]{1,9}([.,][0-9]{1,2})?" placeholder="0.00"
    disabled={busy} value={amount} onChange={event=>setAmount(event.target.value)}/>
   <Button type="submit" disabled={busy}>{tr('Save limit','Αποθήκευση ορίου')}</Button>
   {policy.limits[code]!=null&&<Button type="button" disabled={busy} variant="secondary small" onClick={()=>void save(null)}>{tr('Remove limit','Κατάργηση ορίου')}</Button>}
  </form>}
 </section>;
}

export const FinancePanel=({cid,version,refresh,request}:{cid:string;version:number;refresh:()=>void;request?:string})=>{
 const{language,user,error}=useApp();const L=(k:string)=>cLabel(k,language);const[d,setD]=useState<any>(null),[mode,setMode]=useState(''),[tab,setTab]=useState('invoices'),[selected,setSelected]=useState<any>(null);
 useResourceEffect(()=>{api(`/customers/${cid}/360/finance`).then(setD).catch(error);},[cid,version]);
 useResourceEffect(()=>{if(request)setMode(request.split(':')[0]);},[request]);
 if(!d)return <div data-testid="c360-finance-loading">…</div>;
 return <section><div className="c360-section-top"><h2>{L('accounting')}</h2><div className="c360-actions">{user.permissions.includes('finance.write')&&<><Button data-testid="c360-draft-invoice" variant="secondary small" onClick={()=>setMode('invoices')}><FileText size={15}/>{L('new_invoice')}</Button><Button data-testid="c360-record-payment" variant="secondary small" onClick={()=>setMode('payments')}><Receipt size={15}/>{L('new_payment')}</Button><Button data-testid="c360-request-tokens" variant="secondary small" onClick={()=>setMode('wallet-requests')}><Wallet size={15}/>{L('new_tokens')}</Button></>}<Button data-testid="c360-export-wallet" variant="secondary small" onClick={()=>download(`/customers/${cid}/360/finance/wallet.csv`,'wallet.csv').catch(error)}><Download size={15}/>{L('export_wallet')}</Button></div></div>
 <p className="c360-gate" data-testid="c360-financial-gate">{L('finance_gate')}</p>
 <div className="c360-metrics">{['available','reserved','credited','spent','refunded','current_balance'].map(k=><div key={k}><span>{L(k)}</span><strong data-testid={`c360-wallet-${k}`}>{d.wallet[k]??'—'}</strong></div>)}</div>
 {d.wallet.reconciliation_required&&<p className="c360-error" data-testid="c360-wallet-reconciliation">{language==='el'?'Απαιτείται συμφωνία καθολικού.':'Ledger reconciliation required.'}</p>}
 <p className="c360-muted" data-testid="c360-token-conversion">1 EUR = 1 token · {language==='el'?'Εμπορική προεπιλογή, όχι φορολογική έγκριση.':'Commercial default, not tax approval.'}</p>
 {d.credit_policy&&<CreditLimit key={cid+':'+d.credit_policy.revision} cid={cid} policy={d.credit_policy} totals={d.totals_by_currency} refresh={refresh}/>}
 {Object.entries(d.totals_by_currency).map(([currency,v]:any)=><div className="c360-metrics" key={currency}>{Object.entries(v).map(([k,amount]:any)=><div key={k}><span>{L(k)}</span><strong data-testid={`c360-finance-${currency}-${k}`}>{money(amount,currency,language)}</strong></div>)}</div>)}
 {(d.pos_receipts||[]).length>0&&<details className="c360-record-list" data-testid="c360-pos-receipts"><summary>{language==='el'?'Αποδείξεις φυσικού καταστήματος':'In-store receipts'}</summary>{d.pos_receipts.map((r:any)=><article key={r.id} className="c360-record"><strong>{r.receipt_no}</strong><p>{money(r.amount_total_minor,r.currency,language)} · {r.payment_method} · <DateText value={r.issued_at}/></p>{(r.lines||[]).map((line:any,i:number)=><small key={i} style={{display:'block'}}>{line.name} × {line.quantity} · {money(line.total_minor,r.currency,language)}</small>)}</article>)}</details>}
 <div className="c360-subnav">{['invoices','payments','credit_notes','funding_requests','wallet_entries'].map(k=><button data-testid={`c360-finance-tab-${k}`} className={tab===k?'active':''} key={k} onClick={()=>setTab(k)}>{L(k)}</button>)}</div>
 {d[tab].length?<div className="c360-record-list">{d[tab].map((r:any)=><article className="c360-record" key={r.id} data-testid={`c360-finance-record-${r.id}`}><div className="c360-record-title"><button data-testid={`c360-finance-open-${r.id}`} onClick={()=>setSelected(r)}>{r.invoice_no||r.reference||r.id.slice(0,8)}</button><Badge value={r.status||r.type}/></div><p>{r.amount_tokens!==undefined?`${r.amount_tokens} tokens`:money(r.amount_minor??r.amount_total_minor??r.subtotal_minor??0,r.currency||'EUR',language)}</p><small><DateText value={r.created_at}/>{r.status==='draft'?' · '+L('new_invoice'):''}</small>
  {tab==='credit_notes'&&r.shop_order_id&&r.credit_note_no&&r.status==='issued'&&<Button variant="secondary small" data-testid={'c360-credit-pdf-'+r.id} onClick={()=>download(`/customers/${encodeURIComponent(cid)}/360/finance/credit-notes/${encodeURIComponent(r.id)}/pdf?language=${language==='el'?'el':'en'}`,r.credit_note_no+'.pdf').catch(error)}><Download size={15}/>PDF</Button>}
  {tab==='invoices'&&r.shop_order_id&&r.invoice_no&&['issued','paid','partially_paid','overdue'].includes(r.status)&&<Button variant="secondary small" data-testid={'c360-invoice-pdf-'+r.id} onClick={()=>download(`/customers/${encodeURIComponent(cid)}/360/finance/invoices/${encodeURIComponent(r.id)}/pdf?language=${language==='el'?'el':'en'}`,r.invoice_no+'.pdf').catch(error)}><Download size={15}/>PDF</Button>}
  {tab==='invoices'&&r.payment_methods?.length>0&&<div data-testid={'c360-invoice-paid-via-'+r.id}>
   {r.payment_methods.map((payment:any)=><small key={payment.payment_link_id} style={{display:'block'}}>
    {r.status==='paid'?(language==='el'?'Πληρώθηκε μέσω':'Paid via'):(language==='el'?'Είσπραξη μέσω':'Received via')}
    {' '}{payment.provider_name} · {money(payment.amount_minor,payment.currency,language)}
   </small>)}
  </div>}</article>)}</div>:<div className="c360-empty" data-testid="c360-finance-empty">{L('no_records')}</div>}
 {mode&&<FinanceForm cid={cid} mode={mode} options={d} onClose={()=>setMode('')} onSaved={refresh}/>}
 {selected&&<Modal open title={L(tab)} onClose={()=>setSelected(null)}>{selected.payment_methods?.length>0&&<div data-testid="c360-invoice-payment-history">
   <h3>{language==='el'?'Επιβεβαιωμένες πληρωμές':'Verified payments'}</h3>
   {selected.payment_methods.map((payment:any)=><p key={payment.payment_link_id}>
    {language==='el'?'Είσπραξη μέσω':'Received via'} <strong>{payment.provider_name}</strong>
    {' · '}{money(payment.amount_minor,payment.currency,language)}
    {' · '}{new Date(payment.verified_at).toLocaleDateString(language==='el'?'el-GR':'en-GB')}
   </p>)}
  </div>}<dl className="c360-finance-detail">{Object.entries(selected).filter(([k,v])=>!['request_hash','request_key','customer_id'].includes(k)&&typeof v!=='object'&&v!==null).map(([k,v])=><div key={k}><dt>{L(k)}</dt><dd data-testid={`c360-finance-detail-${k}`}>{String(v)}</dd></div>)}</dl>{selected.lines?.map((l:any,i:number)=><div className="c360-invoice-line" data-testid={`c360-invoice-line-${i}`} key={i}><strong>{l.description}</strong><p>{l.quantity} × {money(l.unit_price_minor,selected.currency,language)} − {money(l.discount_minor,selected.currency,language)}</p><p>{l.tax_treatment} · {money(l.subtotal_minor,selected.currency,language)}</p></div>)}</Modal>}
 </section>;
};
const FinanceForm=({cid,mode,options,onClose,onSaved}:{cid:string;mode:string;options:any;onClose:()=>void;onSaved:()=>void})=>{
 const{language}=useApp();const L=(k:string)=>cLabel(k,language);const[key]=useState(()=>crypto.randomUUID()),[busy,setBusy]=useState(false),[error,setError]=useState<any>(null),[lines,setLines]=useState([newLine()]);
 const[f,setF]=useState<any>(mode==='wallet-requests'?{amount_tokens:1,payment_source:'customer_payment',method:'bank',reference:'',transaction_date:new Date().toISOString().slice(0,10),reason:'',notes:'',invoice_decision:'skip',invoice_id:null,payment_id:null}:mode==='payments'?{amount_minor:0,currency:'EUR',payment_date:new Date().toISOString().slice(0,10),method:'bank',reference:'',invoice_id:null,notes:''}:{currency:'EUR',due_date:'',notes:''});
 return <Modal open onClose={onClose} title={L(mode==='invoices'?'new_invoice':mode==='payments'?'new_payment':'new_tokens')}><form onSubmit={async e=>{e.preventDefault();setBusy(true);setError(null);try{await api(`/customers/${cid}/360/finance/${mode}`,'POST',{...f,...(mode==='invoices'?{lines}:{})},{'Idempotency-Key':key});toast.success(language==='el'?'Αποθηκεύτηκε για έλεγχο — χωρίς καταχώριση.':'Saved for review — nothing posted.');onSaved();onClose();}catch(e){setError(e);}finally{setBusy(false);}}}><InlineError id="c360-finance-error" error={error}/><p className="c360-gate" data-testid="c360-finance-form-gate">{L('finance_gate')}</p><Fields prefix="c360-finance" specs={mode==='wallet-requests'?[...walletSpecs,...(f.invoice_decision==='link'?[{key:'invoice_id',type:'invoice',required:true}]:f.invoice_decision==='existing_payment'?[{key:'payment_id',type:'payment',required:true}]:[])]:mode==='payments'?paymentSpecs:[{key:'currency',required:true},{key:'due_date',type:'date'},{key:'notes',type:'textarea'}]} f={f} setF={setF} options={{...options,payments:options.payments.filter((p:any)=>['posted','confirmed'].includes(p.status))}}/>
 {mode==='invoices'&&<>{lines.map((line,i)=><fieldset className="c360-invoice-line" key={i}><Fields prefix={`c360-line-${i}`} specs={lineSpecs} f={line} setF={v=>setLines(lines.map((l,n)=>n===i?v:l))}/>{lines.length>1&&<Button type="button" variant="secondary small" data-testid={`c360-remove-line-${i}`} onClick={()=>setLines(lines.filter((_,n)=>n!==i))}><Trash2 size={14}/>{L('remove')}</Button>}</fieldset>)}<Button type="button" variant="secondary small" data-testid="c360-add-invoice-line" onClick={()=>setLines([...lines,newLine()])}><Plus size={15}/>{L('add')}</Button></>}
 <FormActions busy={busy} onClose={onClose}/></form></Modal>;
};