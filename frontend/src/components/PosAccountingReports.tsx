import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Empty,Notice} from './Elements';

const money=(minor:any,language:string)=>((Number(minor)||0)/100).toLocaleString(language==='el'?'el-CY':'en-IE',{style:'currency',currency:'EUR'});
const date=(value:any,language:string)=>value?new Date(value).toLocaleString(language==='el'?'el-GR':'en-GB'):'—';

export default function PosAccountingReports(){
 const{user,error,language}=useApp();
 const canReadShifts=user.permissions.includes('pos.read');
 const canReadTerminals=user.permissions.includes('pos.report.read')||user.permissions.includes('pos.manage');
 const[terminals,setTerminals]=useState<any[]>([]),[shifts,setShifts]=useState<any[]>([]),[loading,setLoading]=useState(true);
 useResourceEffect(()=>{
  let live=true;
  setLoading(true);
  Promise.all([
   canReadTerminals?api('/pos/terminals'):Promise.resolve([]),
   canReadShifts?api('/pos/shifts?status=all&limit=100'):Promise.resolve([]),
  ]).then(([terminalRows,shiftRows])=>{
   if(live){setTerminals(terminalRows||[]);setShifts(shiftRows||[]);}
  }).catch(error).finally(()=>{if(live)setLoading(false);});
  return()=>{live=false;};
 },[canReadShifts,canReadTerminals]);
 if(!canReadShifts&&!canReadTerminals)return null;
 const el=language==='el';
 return <section className="detail-section" data-testid="accounting-pos-reports">
  <h2>{el?'Αναφορές POS':'POS reports'}</h2>
  <p>{el?'Κατάσταση τερματικών και βάρδιες ταμείου για οικονομικό έλεγχο.':'Terminal health and cashier shifts for accounting review.'}</p>
  {loading?<div className="page-loading"><span className="loader"/></div>:<>
   {canReadTerminals&&<section className="workspace-section" data-testid="accounting-pos-terminals">
    <h3>{el?'Τερματικά':'Terminals'}</h3>
    {terminals.length?<div className="table-wrap"><table><thead><tr><th>{el?'Τερματικό':'Terminal'}</th><th>{el?'Τοποθεσία':'Location'}</th><th>{el?'Κατάσταση':'Status'}</th><th>{el?'Πάροχος καρτών':'Card provider'}</th><th>{el?'Τελευταία σύνδεση':'Last seen'}</th></tr></thead><tbody>{terminals.map(row=><tr key={row.id} data-testid={'accounting-pos-terminal-'+row.id}><td>{row.name}</td><td>{row.location_name||'—'}</td><td><Badge value={row.status}/></td>
   <td data-testid={'accounting-pos-provider-'+row.id}>{row.payment_provider==='revolut'?'Revolut Business':row.payment_provider==='stripe'?'Stripe':'—'}</td>
   <td>{date(row.last_seen_at,language)}</td></tr>)}</tbody></table></div>:<Empty title={el?'Δεν υπάρχουν τερματικά':'No POS terminals'} detail={el?'Δεν έχουν εγγραφεί τερματικά POS.':'No POS terminals have been registered.'}/>}
   </section>}
   {canReadShifts&&<section className="workspace-section" data-testid="accounting-pos-shifts">
    <h3>{el?'Βάρδιες ταμείου':'Cashier shifts'}</h3>
    {shifts.length?<div className="table-wrap"><table><thead><tr><th>{el?'Τερματικό':'Terminal'}</th><th>{el?'Άνοιγμα':'Opened'}</th><th>{el?'Κλείσιμο':'Closed'}</th><th>{el?'Κατάσταση':'Status'}</th><th>{el?'Μετρητά από πωλήσεις':'Cash sales'}</th><th>{el?'Εισροές / εκροές':'Cash in / out'}</th><th>{el?'Αναμενόμενα / καταμετρημένα':'Expected / counted'}</th></tr></thead><tbody>{shifts.map(row=><tr key={row.id} data-testid={'accounting-pos-shift-'+row.id}><td>{row.terminal_name||row.terminal_id?.slice(0,8)||'—'}</td><td>{date(row.opened_at,language)}</td><td>{date(row.closed_at,language)}</td><td><Badge value={row.status}/></td><td>{money(row.cash_sales_minor,language)}</td><td>{money(row.cash_in_minor,language)} / {money(row.cash_out_minor,language)}</td><td>{row.expected_cash_minor==null?'—':money(row.expected_cash_minor,language)} / {row.counted_cash_minor==null?'—':money(row.counted_cash_minor,language)}</td></tr>)}</tbody></table></div>:<Empty title={el?'Δεν υπάρχουν βάρδιες':'No cashier shifts'} detail={el?'Δεν έχουν καταγραφεί βάρδιες POS.':'No POS cashier shifts have been recorded.'}/>}
   </section>}
  </>}
  <Notice>{el?'Οι βάρδιες είναι λειτουργικά αρχεία POS. Η οριστικοποίηση πώλησης, ο φορολογικός υπολογισμός και η νόμιμη έκδοση παραμένουν απενεργοποιημένα.':'These are operational POS records. Sale finalization, tax calculation and statutory receipt issuance remain disabled.'}</Notice>
 </section>;
}
