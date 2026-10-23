import React, {useCallback, useEffect, useState} from 'react';
import {ArrowLeft, CheckCircle2, FileText, ShieldCheck} from 'lucide-react';
import {publicApi} from '../api';
import {useApp} from '../context';

const Button=({children,variant='',...props}:React.ButtonHTMLAttributes<HTMLButtonElement>&{variant?:string})=><button {...props} type={props.type||'button'} className={`btn ${variant} ${props.className||''}`}>{children}</button>;
const Field=({label,children}:{label:string;children:React.ReactNode})=><label className="field"><span>{label}</span>{children}</label>;

const quoteMoney = (minor:number, currency:string, language:string) => new Intl.NumberFormat(
  language === 'el' ? 'el-CY' : 'en-GB', {style:'currency', currency},
).format((minor || 0) / 100);

export default function QuoteResponsePage(){
 const {language} = useApp();
 const greek = language === 'el';
 const [token] = useState(()=>new URLSearchParams(window.location.hash.slice(1)).get('token') || '');
 const [quote,setQuote] = useState<any>(null);
 const [loading,setLoading] = useState(true);
 const [busy,setBusy] = useState(false);
 const [selectedOptionId,setSelectedOptionId] = useState('');
 const [acknowledged,setAcknowledged] = useState(false);
 const [message,setMessage] = useState('');
 const [failure,setFailure] = useState('');
 const [completed,setCompleted] = useState('');
 const [orderCreated,setOrderCreated] = useState(false);
 const t=useCallback((en:string,el:string)=>greek?el:en,[greek]);

 useEffect(()=>{
  if(token) window.history.replaceState(null,'',window.location.pathname);
  if(!token){setFailure(t('This quote link is missing or expired. Contact RTEQ for help.','Ο σύνδεσμος της προσφοράς λείπει ή έχει λήξει. Επικοινωνήστε με την RTEQ.'));setLoading(false);return;}
  publicApi('/sales/quotes/public/view','POST',{token})
   .then((value:any)=>{setQuote(value);if(!value?.alternatives?.length)setSelectedOptionId('main');})
   .catch((e:any)=>setFailure(e.message || t('This quote link is invalid or expired.','Ο σύνδεσμος της προσφοράς δεν είναι έγκυρος ή έχει λήξει.')))
   .finally(()=>setLoading(false));
 },[token,t]);

 const respond=async(decision:'accept'|'decline')=>{
  setBusy(true);setFailure('');
  try{
   const selectedOptionIdForResponse=decision==='accept'?(selectedOptionId||'main'):'main';
   const result=await publicApi('/sales/quotes/public/respond','POST',{
    token,decision,selected_option_id:selectedOptionIdForResponse,
    acknowledges_tax_pending:decision==='accept'&&acknowledged,message:message.trim(),
   });
   setCompleted(decision);
   setOrderCreated(decision==='accept'&&result.order_created===true);
  }catch(e:any){setFailure(e.message || t('We could not record your response.','Δεν ήταν δυνατή η καταχώριση της απάντησής σας.'));}
  finally{setBusy(false);}
 };

 const selectedOptionTitle=selectedOptionId==='main'?quote?.title:
  quote?.alternatives?.find((option:any)=>option.id===selectedOptionId)?.title;

 if(loading)return <main className="quote-response-page"><div className="quote-response-card" role="status">{t('Loading quote…','Φόρτωση προσφοράς…')}</div></main>;
 if(failure&&!quote)return <main className="quote-response-page"><div className="quote-response-card"><ShieldCheck size={26}/><h1>{t('Quote link unavailable','Ο σύνδεσμος προσφοράς δεν είναι διαθέσιμος')}</h1><p role="alert">{failure}</p><a href="/" className="btn secondary"><ArrowLeft size={16}/>{t('RTEQ home','Αρχική RTEQ')}</a></div></main>;

 return <main className="quote-response-page">
  <article className="quote-response-card" data-testid="quote-response-page">
   <header><span className="quote-response-icon"><FileText size={21}/></span><span className="eyebrow">RTEQ SOLUTIONS</span><h1>{quote?.title}</h1><p>{quote?.company_name}</p></header>
   {completed?<section className="quote-response-result" role="status" data-testid="quote-response-complete"><CheckCircle2 size={30}/><h2>{completed==='accept'?t(orderCreated?'Accepted order recorded':'Acceptance recorded; order processing',orderCreated?'Η αποδεκτή παραγγελία καταχωρίστηκε':'Η αποδοχή καταχωρίστηκε· η παραγγελία ετοιμάζεται') :t('Decline recorded','Η απόρριψή σας καταχωρίστηκε')}</h2><p>{completed==='accept'?<>{t('Accepted package:','Πακέτο που έγινε αποδεκτό:')} <strong>{selectedOptionTitle}</strong>. {t('Your accepted proposal is recorded as an order pending VAT review. RTEQ will confirm any applicable tax and next steps separately. No payment has been requested, no invoice has been issued, and fulfillment has not started.','Η αποδεκτή πρότασή σας καταχωρίστηκε ως παραγγελία που εκκρεμεί φορολογικό έλεγχο. Η RTEQ θα επιβεβαιώσει χωριστά τυχόν φόρο και τα επόμενα βήματα. Δεν ζητήθηκε πληρωμή, δεν εκδόθηκε τιμολόγιο και δεν ξεκίνησε η εκτέλεση.')}</> :t('Your response has been recorded. No order was created.','Η απάντησή σας καταχωρίστηκε. Δεν δημιουργήθηκε παραγγελία.')}</p></section>
    :<>
     <div className="quote-response-meta"><span>{t('Version','Έκδοση')} {quote?.version}</span><span>{t('Valid until','Ισχύει έως')} {quote?.valid_until}</span></div>
     <div className="quote-response-tax"><ShieldCheck size={17}/><span>{t('Prices are before VAT. Accepting records an internal order pending tax review. No payment is requested, invoice issued, or fulfillment started until review is complete.','Οι τιμές είναι προ ΦΠΑ. Η αποδοχή καταχωρίζει εσωτερική παραγγελία που εκκρεμεί φορολογικό έλεγχο. Δεν ζητείται πληρωμή, δεν εκδίδεται τιμολόγιο και δεν ξεκινά η εκτέλεση πριν ολοκληρωθεί ο έλεγχος.')}</span></div>
     {quote?.alternatives?.length>0&&<fieldset className="quote-response-package-picker" data-testid="quote-response-package-picker"><legend>{t('Choose one package','Επιλέξτε ένα πακέτο')}</legend><label className={`quote-response-package ${selectedOptionId==='main'?'selected':''}`}><input type="radio" name="quote-package" value="main" checked={selectedOptionId==='main'} onChange={()=>setSelectedOptionId('main')} data-testid="quote-response-package-main"/><span><strong>{t('Main proposal','Κύρια πρόταση')}</strong><small>{quote.title}</small></span><strong>{quoteMoney(quote.net_subtotal_minor,quote.currency,language)}</strong></label>{quote.alternatives.map((option:any,index:number)=><label className={`quote-response-package ${selectedOptionId===option.id?'selected':''}`} key={option.id||index}><input type="radio" name="quote-package" value={option.id} checked={selectedOptionId===option.id} onChange={()=>setSelectedOptionId(option.id)} data-testid={`quote-response-package-${option.id}`}/><span><strong>{t('Alternative','Εναλλακτική')}: {option.title}</strong><small>{option.lines.length} {t('line items','γραμμές προϊόντων')}</small></span><strong>{quoteMoney(option.net_subtotal_minor,quote.currency,language)}</strong></label>)}</fieldset>}
     <section className="quote-response-items"><h2>{t('Proposal','Πρόταση')}</h2>{quote?.lines?.map((line:any,index:number)=><div className="quote-response-line" key={index}><span><strong>{line.title}</strong><small>{line.quantity} × {quoteMoney(line.unit_price_minor,quote.currency,language)}</small></span><strong>{quoteMoney(line.subtotal_minor,quote.currency,language)}</strong></div>)}
      <div className="quote-response-total"><span>{t('Subtotal','Υποσύνολο')}</span><strong>{quoteMoney(quote?.subtotal_minor,quote?.currency,language)}</strong></div>
      {quote?.discount_minor>0&&<div className="quote-response-total"><span>{t('Discount','Έκπτωση')}</span><strong>−{quoteMoney(quote.discount_minor,quote.currency,language)}</strong></div>}
      <div className="quote-response-total final"><span>{t('Total before VAT','Σύνολο προ ΦΠΑ')}</span><strong>{quoteMoney(quote?.net_subtotal_minor,quote?.currency,language)}</strong></div>
     </section>
     {quote?.alternatives?.length>0&&<section className="quote-response-items"><h2>{t('Optional alternatives','Προαιρετικές εναλλακτικές')}</h2>{quote.alternatives.map((option:any,index:number)=><div className="quote-response-option" key={index}><strong>{option.title}</strong>{option.lines.map((line:any,lineIndex:number)=><div className="quote-response-line" key={lineIndex}><span>{line.title}<small>{line.quantity} × {quoteMoney(line.unit_price_minor,quote.currency,language)}</small></span><strong>{quoteMoney(line.subtotal_minor,quote.currency,language)}</strong></div>)}<div className="quote-response-total final"><span>{t('Option total before VAT','Σύνολο επιλογής προ ΦΠΑ')}</span><strong>{quoteMoney(option.net_subtotal_minor,quote.currency,language)}</strong></div></div>)}</section>}
     <details className="quote-response-terms"><summary>{t('Commercial terms','Εμπορικοί όροι')}</summary>{[['Payment',quote.payment_terms],['Delivery',quote.delivery_terms],['Warranty',quote.warranty_terms],['License',quote.license_terms]].filter(([,value])=>!!value).map(([label,value]:any)=><p key={label}><strong>{t(label,({Payment:'Πληρωμή',Delivery:'Παράδοση',Warranty:'Εγγύηση',License:'Άδεια'} as any)[label])}</strong><br/>{value}</p>)}</details>
     <Field label={t('Message (optional)','Μήνυμα (προαιρετικό)')}><textarea maxLength={1000} value={message} onChange={e=>setMessage(e.target.value)} data-testid="quote-response-message"/></Field>
     <label className="quote-response-ack"><input type="checkbox" checked={acknowledged} onChange={e=>setAcknowledged(e.target.checked)} data-testid="quote-response-tax-ack"/><span>{t('I understand the proposal is before VAT and any applicable tax will be confirmed separately.','Κατανοώ ότι η πρόταση είναι προ ΦΠΑ και τυχόν εφαρμοστέος φόρος θα επιβεβαιωθεί χωριστά.')}</span></label>
     {failure&&<p className="quote-response-error" role="alert">{failure}</p>}
     <div className="quote-response-actions"><Button variant="secondary" disabled={busy} onClick={()=>respond('decline')}>{t('Decline proposal','Απόρριψη πρότασης')}</Button><Button disabled={busy||!acknowledged||(quote?.alternatives?.length>0&&!selectedOptionId)} onClick={()=>respond('accept')} data-testid="quote-response-accept">{busy?t('Sending…','Αποστολή…'):t('Accept selected package','Αποδοχή επιλεγμένου πακέτου')}</Button></div>
    </>}
   <footer>{t('Questions? Contact RTEQ Solutions through your usual contact channel.','Ερωτήσεις; Επικοινωνήστε με την RTEQ Solutions μέσω του συνήθους καναλιού επικοινωνίας.')}</footer>
  </article>
 </main>;
}
