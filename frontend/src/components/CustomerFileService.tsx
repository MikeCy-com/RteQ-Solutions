import React from 'react';
import {ArrowUpRight,Cpu,FileCheck2,FileDown,FileUp,ShieldCheck} from 'lucide-react';
import {Link} from 'react-router-dom';
import {Badge,DateText} from './Elements';
import './CustomerFileService.css';

export function CustomerFileServiceIntro({language}:{language:string}){
 const el=language==='el';
 const steps=[
  {icon:Cpu,title:el?'Όχημα & υπηρεσία':'Vehicle & service',copy:el?'Επιλέξτε τι χρειάζεστε.':'Choose what you need.'},
  {icon:FileUp,title:el?'Αρχικό αρχείο':'Original read',copy:el?'Ανεβάστε το αρχείο από το εργαλείο σας.':'Send the read from your tuning tool.'},
  {icon:ShieldCheck,title:el?'Εξειδικευμένη επεξεργασία':'Expert handling',copy:el?'Έλεγχος ασφαλείας και ανεξάρτητη έγκριση.':'Safety scan and independent approval.'},
  {icon:FileDown,title:el?'Ασφαλής παράδοση':'Secure delivery',copy:el?'Παραλάβετε το εγκεκριμένο αρχείο εδώ.':'Download only the approved version.'},
 ];
 return <section className="customer-file-intro" aria-label={el?'Οδηγός File Service':'File Service guide'}>
  <div className="customer-file-intro-lead">
   <p className="customer-file-eyebrow">RTEQ / FILE SERVICES</p>
   <h2>{el?'Το αρχικό σας αρχείο. Στα σωστά χέρια.':'Your original file. In the right hands.'}</h2>
   <p>{el?'Μία παραγγελία για το αρχικό αρχείο, τις επεξεργασμένες εκδόσεις και την τελική παράδοση. Ξεκινήστε από το «Αίτημα υπηρεσίας».':'One order connects your original ECU / TCU read, our technical work, every revision and your approved download. Start with Request file service.'}</p>
   <div className="customer-file-intro-tags"><span>{el?'Κρυπτογραφικά ελεγχόμενη ακεραιότητα':'File integrity checked'}</span><span>{el?'Παρακολούθηση σε πραγματικό χρόνο μετά την ανανέωση':'Track status in your account'}</span></div>
  </div>
  <div className="customer-file-intro-visual" aria-hidden="true">
   <div className="customer-file-chip"><Cpu size={39}/><small>ECU / TCU</small></div>
   <div className="customer-file-signal"><i/><i/><i/></div>
   <div className="customer-file-vault"><FileCheck2 size={43}/><small>RTEQ FILE DESK</small></div>
  </div>
  <ol className="customer-file-steps">
   {steps.map((step,index)=><li key={index}><span className="customer-file-step-icon"><step.icon size={18}/></span><span><b>{index+1}. {step.title}</b><small>{step.copy}</small></span></li>)}
  </ol>
 </section>;
}

const actionFor=(status:string,el:boolean)=>{
 if(status==='draft')return el?'Συνέχεια αιτήματος':'Continue request';
 if(status==='fulfilled')return el?'Λήψη παραδοθέντων αρχείων':'Open approved download';
 if(status==='partially_fulfilled')return el?'Δείτε τα διαθέσιμα αρχεία':'View available files';
 if(status==='cancelled')return el?'Ιστορικό παραγγελίας':'View order history';
 return el?'Παρακολούθηση αιτήματος':'Track this request';
};

export function CustomerFileOrderCards({orders,language,local}:{
 orders:any[];language:string;local:(value:any)=>string;
}){
 const el=language==='el';
 return <div className="customer-file-orders" data-testid="customer-file-order-cards">
  {orders.map(order=><article className="customer-file-order" data-testid={`file-order-${order.id}`} key={order.id}>
   <div className="customer-file-order-top"><span className="customer-file-order-number">{order.order_no}</span>{order.status==='fulfilled'?<span className="file-order-closed-badge" data-testid={`closed-file-order-${order.id}`}>{el?'Κλειστή · Παραδόθηκε':'Closed · Delivered'}</span>:order.status==='revision_requested'?<span className="file-order-reopen-badge">{el?'Άνοιξε ξανά · Διόρθωση':'Reopened · Revision'}</span>:<Badge value={order.status}/>}</div>
   <h3>{order.vehicle|| (el?'Όχημα υπό συμπλήρωση':'Vehicle not specified')}</h3>
   <p>{(order.items||[]).map((item:any)=>local(item.name)).filter(Boolean).join(' · ')|| (el?'Αίτημα επεξεργασίας αρχείου':'File processing request')}</p>
   <div className="customer-file-order-meta"><span>{order.token_total??0} {el?'μονάδες':'tokens'}</span><span><DateText value={order.created_at}/></span></div>
   <Link to={`/portal/files/${order.id}`} className="customer-file-order-link" data-testid={`open-file-order-${order.id}`}>{actionFor(order.status,el)}<ArrowUpRight size={16}/></Link>{order.status==='fulfilled'&&<Link className="text-link" to={`/portal/files/${order.id}`} data-testid={`reopen-file-order-${order.id}`}>{el?'Αναφορά προβλήματος':'Report a problem'}</Link>}
  </article>)}
 </div>;
}
