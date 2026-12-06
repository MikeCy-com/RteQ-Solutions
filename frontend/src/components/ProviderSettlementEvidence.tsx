import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice,Modal} from './Elements';

export default function ProviderSettlementEvidence(){
 const {language,user,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [channel,setChannel]=useState('online_shop'),[page,setPage]=useState(1),[rows,setRows]=useState<any[]>([]),[loaded,setLoaded]=useState(false),[more,setMore]=useState(false),[busy,setBusy]=useState(false),[selected,setSelected]=useState<any>(null),[report,setReport]=useState('');
 const money=(n:number|null|undefined,currency:string)=>n==null?'—':(n/100).toLocaleString(el?'el-CY':'en-CY',{style:'currency',currency});
 const load=async(next=page)=>{const result=await api('/finance/settlements?'+new URLSearchParams({channel,page:String(next)}));setRows(result.items);setMore(result.has_more);setPage(next);setLoaded(true);};
 const refresh=async(next=page)=>{if(busy)return;setBusy(true);try{await load(next);}catch(e){error(e);}finally{setBusy(false);}};
 const reconcile=async(e:React.FormEvent)=>{e.preventDefault();if(!selected||busy)return;setBusy(true);try{
 await api('/finance/settlements/refresh','POST',{channel,source_id:selected.source_id,report_id:selected.provider==='revolut'?report.trim():null});
 setSelected(null);await load();
 }catch(e){error(e);}finally{setBusy(false);}};
 return <section className="detail-section" data-testid="provider-settlement-evidence">
 <h2>{t('Merchant settlement evidence','Στοιχεία εκκαθάρισης παρόχων')}</h2>
 <Notice>{t('Verified provider fees and balance movements are not bank deposits. Missing evidence is not a zero fee. Ledger posting and bank reconciliation require separate review.','Τα επαληθευμένα έξοδα και οι κινήσεις παρόχων δεν αποτελούν τραπεζικές καταθέσεις. Η έλλειψη στοιχείων δεν σημαίνει μηδενική προμήθεια. Απαιτείται ξεχωριστός λογιστικός έλεγχος.')}</Notice>
 <Field label={t('Payment channel','Κανάλι πληρωμής')}><select disabled={busy} value={channel} onChange={e=>{setChannel(e.target.value);setRows([]);setPage(1);setLoaded(false);setMore(false);}}><option value="online_shop">{t('Online shop','Ηλεκτρονικό κατάστημα')}</option><option value="issued_invoices">{t('Invoice links','Σύνδεσμοι τιμολογίων')}</option><option value="pos">POS</option></select></Field>
 <Button disabled={busy} variant="secondary" onClick={()=>void refresh(1)}>{t('Load verified collections','Φόρτωση επαληθευμένων εισπράξεων')}</Button>
 {loaded&&<div className="table-wrap"><table><thead><tr>{[t('Provider','Πάροχος'),t('Reference','Αναφορά'),t('Gross','Μικτό'),t('Refunded','Επιστροφές'),t('Fees','Προμήθειες'),t('Provider net','Καθαρό παρόχου'),t('Evidence','Στοιχεία')].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.source_id}><td>{r.provider}</td><td>{r.source_id}</td><td>{money(r.gross_minor,r.currency)}</td><td>{money(r.refunded_minor,r.currency)}</td><td>{money(r.evidence?.fee_minor,r.currency)}</td><td>{money(r.evidence?.provider_net_minor,r.currency)}</td><td>{r.evidence?<small>{r.evidence.verified_at}</small>:<small>{t('Not reconciled','Εκκρεμεί')}</small>}{user.permissions.includes('finance.approve')&&<Button variant="secondary small" disabled={busy} onClick={()=>{setSelected(r);setReport('');}}>{t('Verify evidence','Επαλήθευση')}</Button>}</td></tr>)}</tbody></table>{!rows.length&&<p>{t('No eligible collections.','Δεν υπάρχουν επιλέξιμες εισπράξεις.')}</p>}</div>}
 {loaded&&<div><Button variant="secondary small" disabled={busy||page===1} onClick={()=>void refresh(page-1)}>{t('Previous','Προηγούμενη')}</Button> {page} <Button variant="secondary small" disabled={busy||!more} onClick={()=>void refresh(page+1)}>{t('Next','Επόμενη')}</Button></div>}
 {selected&&<Modal open title={t('Reconcile provider evidence','Συμφωνία στοιχείων παρόχου')} onClose={()=>!busy&&setSelected(null)}><form onSubmit={reconcile}><p>{selected.provider} · {money(selected.gross_minor,selected.currency)}</p>{selected.provider==='revolut'&&<Field label={t('Completed Merchant settlement report UUID','UUID ολοκληρωμένης κατάστασης εκκαθάρισης')}><input required value={report} maxLength={36} onChange={e=>setReport(e.target.value)} placeholder="00000000-0000-0000-0000-000000000000"/></Field>}<Notice>{t('Read-only provider verification. No money moves and no ledger entry is posted.','Επαλήθευση μόνο ανάγνωσης. Δεν μεταφέρονται χρήματα και δεν γίνεται λογιστική εγγραφή.')}</Notice><Button disabled={busy||(selected.provider==='revolut'&&!/^[0-9a-f-]{36}$/i.test(report.trim()))}>{t('Retrieve and reconcile','Ανάκτηση και συμφωνία')}</Button></form></Modal>}
 </section>;
}
