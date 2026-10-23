import React,{useState} from 'react';
import {Award,Plus,ShieldCheck} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Button,DateText,Empty,Field,FormActions,Modal,Notice} from './Elements';

type Props={customerId:string;staffView?:boolean};
const newRequestId=()=>globalThis.crypto?.randomUUID?.()||`points-${Date.now()}-${Math.random().toString(36).slice(2)}`;

export default function LoyaltyPoints({customerId,staffView=false}:Props){
 const{error,language,user}=useApp();
 const greek=language==='el';
 const[data,setData]=useState<any>(null);
 const[open,setOpen]=useState(false);
 const[busy,setBusy]=useState(false);
 const[requestKey,setRequestKey]=useState(newRequestId);
 const[form,setForm]=useState({direction:'credit',points:1,reason:'',customer_note:''});
 const load=()=>api(`/loyalty/${encodeURIComponent(customerId)}`).then(setData).catch(error);
 useResourceEffect(()=>{load();},[customerId]);
 const canAdjust=staffView&&user?.permissions?.includes('tuning.points.manage')&&data?.ledger_reconciled;
 const copy=greek?{
  title:'Πόντοι επιβράβευσης',balance:'Διαθέσιμο υπόλοιπο πόντων',ledger:'Ιστορικό πόντων',
  note:'Οι πόντοι είναι ξεχωριστοί από το χρηματικό πορτοφόλι και δεν έχουν ισοτιμία με νόμισμα.',
  inactive:'Τα κέρδη και οι εξαργυρώσεις παραμένουν απενεργοποιημένα μέχρι να διαμορφωθούν κανόνες.',
  configured:'Οι κανόνες έχουν αποθηκευτεί. Τα κέρδη παραμένουν απενεργοποιημένα μέχρι να συνδεθεί επαληθευμένη πηγή πληρωμένων παραγγελιών και επιστροφών και να υλοποιηθεί η εξαργύρωση.',
  noRows:'Δεν υπάρχει ακόμη δραστηριότητα πόντων',adjust:'Χειροκίνητη προσαρμογή',credit:'Πίστωση πόντων',debit:'Αφαίρεση πόντων',
  points:'Πόντοι',reason:'Εσωτερική αιτιολογία',customerNote:'Περιγραφή προς τον πελάτη',save:'Καταχώριση προσαρμογής',
  reconciliation:'Το υπόλοιπο δεν συμφωνεί με το καθολικό. Οι αλλαγές έχουν αποκλειστεί μέχρι να ελεγχθεί το καθολικό.',
  saved:'Η προσαρμογή πόντων καταχωρίστηκε',amount:'Πόντοι',type:'Τύπος',date:'Ημερομηνία',details:'Περιγραφή',empty:'Δεν υπάρχουν εγγραφές'
 }:{
  title:'Loyalty points',balance:'Available points balance',ledger:'Points history',
  note:'Points are separate from the monetary wallet and have no currency conversion.',
  inactive:'Earning and redemption stay disabled until rules are configured.',
  configured:'Rules are saved. Earning stays disabled until a verified paid-order and refund source is connected and redemption is implemented.',
  noRows:'No points activity yet',adjust:'Manual adjustment',credit:'Credit points',debit:'Debit points',
  points:'Points',reason:'Internal reason',customerNote:'Customer visible description',save:'Record adjustment',
  reconciliation:'The balance does not match its ledger. Adjustments are blocked until the ledger is reviewed.',
  saved:'Points adjustment recorded',amount:'Points',type:'Type',date:'Date',details:'Description',empty:'No entries'
 };
 const submit=async(event:React.FormEvent)=>{
  event.preventDefault();setBusy(true);
  try{
   await api(`/loyalty/${encodeURIComponent(customerId)}/adjustments`,'POST',form,{'Idempotency-Key':requestKey});
   setOpen(false);setForm({direction:'credit',points:1,reason:'',customer_note:''});setRequestKey(newRequestId());
   await load();toast.success(copy.saved);
  }catch(e){error(e);}finally{setBusy(false);}
 };
 if(!data)return <div className="workspace-section" data-testid="loyalty-loading"><div className="section-header"><h2>{copy.title}</h2></div><div className="c360-empty">…</div></div>;
 return <section className="workspace-section" data-testid="loyalty-points-panel">
  <div className="section-header"><h2><Award size={17}/>{copy.title}</h2>{canAdjust&&<Button variant="secondary small" data-testid="loyalty-adjust-open" onClick={()=>setOpen(true)}><Plus size={14}/>{copy.adjust}</Button>}</div>
  <div className="c360-metrics"><div><span>{copy.balance}</span><strong data-testid="loyalty-points-balance">{data.points_balance??'—'}</strong></div></div>
  <Notice>{copy.note} {data.program_state==='configured_but_posting_gated'?copy.configured:copy.inactive}</Notice>
  {!data.ledger_reconciled&&<p className="c360-error" role="alert" data-testid="loyalty-reconciliation-warning">{copy.reconciliation}</p>}
  {data.entries?.length?<div className="table-wrap"><table><thead><tr><th>{copy.date}</th><th>{copy.type}</th><th>{copy.amount}</th><th>{copy.details}</th></tr></thead><tbody>{data.entries.map((entry:any)=><tr key={entry.id} data-testid={`loyalty-entry-${entry.id}`}><td><DateText value={entry.created_at}/></td><td><Badge value={entry.type}/></td><td>{entry.points_delta>0?'+':''}{entry.points_delta}</td><td>{entry.customer_note||entry.reason||'—'}</td></tr>)}</tbody></table></div>:<Empty title={copy.noRows} detail={copy.empty}/>}
  {staffView&&<div className="section-header"><small><ShieldCheck size={14}/>{greek?'Προβολή μόνο για εξουσιοδοτημένο προσωπικό':'Visible to authorized staff only'}</small></div>}
  <Modal open={open} onClose={()=>{if(!busy)setOpen(false);}} title={copy.adjust}>
   <form onSubmit={submit}>
    <Field label={copy.type}><select data-testid="loyalty-adjust-direction" value={form.direction} onChange={e=>setForm({...form,direction:e.target.value})}><option value="credit">{copy.credit}</option><option value="debit">{copy.debit}</option></select></Field>
    <Field label={copy.points}><input data-testid="loyalty-adjust-points" type="number" min={1} max={1000000} step={1} required value={form.points} onChange={e=>setForm({...form,points:Number(e.target.value)})}/></Field>
    <Field label={copy.reason}><textarea data-testid="loyalty-adjust-reason" minLength={8} maxLength={500} required value={form.reason} onChange={e=>setForm({...form,reason:e.target.value})}/></Field>
    <Field label={copy.customerNote}><textarea data-testid="loyalty-adjust-customer-note" minLength={3} maxLength={180} required value={form.customer_note} onChange={e=>setForm({...form,customer_note:e.target.value})}/></Field>
    <FormActions busy={busy} onClose={()=>setOpen(false)}/>
   </form>
  </Modal>
 </section>;
}
