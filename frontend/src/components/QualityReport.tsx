import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import './quality-report.css';

const links=[
 ['audit','Audit trail','Ιστορικό ελέγχου'],
 ['integrations&integration=role_capabilities','Role permissions','Δικαιώματα ρόλων'],
 ['integrations&integration=delivery_providers','Delivery providers','Πάροχοι αποστολής'],
 ['integrations&integration=email_outbox','Email recovery','Ανάκτηση email'],
 ['integrations&integration=ai_outbox','AI recovery','Ανάκτηση AI'],
 ['integrations&integration=file_scans','File scans','Έλεγχοι αρχείων'],
 ['integrations&integration=ai','AI and knowledge','AI και γνώση']
];

export default function QualityReport({el}:{el:boolean}){
 const t=(en:string,gr:string)=>el?gr:en;
 const [report,setReport]=useState<any>(),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 const run=async()=>{
  setBusy(true);setFailed(false);setReport(null);
  try{setReport(await api('/admin/quality-report'));}catch{setFailed(true);}finally{setBusy(false);}
 };
 const sections=report?.sections;
 const answers=sections?.answers?.value;
 const scores=answers?.scores;
 const data=sections?.catalogue?.value;
 const labels:Record<string,string>={
  staff:t('Staff activity','Δραστηριότητα προσωπικού'),lookup:t('Database lookup','Αναζήτηση βάσης'),
  catalogue:t('Catalogue','Κατάλογος'),answers:t('Conversations','Συνομιλίες'),
  devices:t('Brand and serial number','Μάρκα και σειριακός αριθμός'),emails:t('Customer email','Email πελάτη'),
  unanswered:t('Unanswered','Χωρίς απάντηση'),incorrect:t('Incorrect','Λάθος απάντηση'),unhelpful:t('Unhelpful','Δεν βοήθησε'),
  product:t('Product','Προϊόν'),location:t('Location','Τοποθεσία'),hours:t('Hours','Ωράριο'),key_quote:t('Key quote','Προσφορά κλειδιού'),general:t('General','Γενικά')
 };
 const score=(yes=0,no=0)=>yes+no?Math.round(100*yes/(yes+no))+'% ('+yes+'/'+(yes+no)+')':t('No ratings','Χωρίς αξιολογήσεις');
 return <section className="quality-report">
  <h2>{t('Business and quality checks','Έλεγχοι επιχείρησης και ποιότητας')}</h2>
  <nav>{links.map(([tab,en,gr])=><Link className="text-link" key={tab} to={'/workspace/settings?tab='+tab}>{el?gr:en} ↗</Link>)}</nav>
  <button type="button" className="btn secondary" data-testid="quality-run" disabled={busy} onClick={()=>void run()}>
   {busy?t('Checking…','Έλεγχος…'):t('Run checks','Εκτέλεση ελέγχων')}</button>
  {failed&&<p role="alert">{t('Could not run checks. Verify your MFA session and retry.','Αδυναμία ελέγχου. Ελέγξτε τη συνεδρία MFA και δοκιμάστε ξανά.')}</p>}
  {sections&&<>
   <p>{t('Checked','Έλεγχος')} · {new Date(report.checked_at).toLocaleString(el?'el-GR':'en-GB')}</p>
   <div className="quality-times">{Object.entries(sections).map(([key,row]:any)=>
    <span key={key}>{labels[key]} · {row.unavailable?t('Unavailable','Μη διαθέσιμο'):row.ms+' ms'}</span>)}</div>
   {answers&&<article>
    <h3>{t('Answer reviews · 30 days','Έλεγχοι απαντήσεων · 30 ημέρες')}</h3>
    <p>{t('Staff-rated AI accuracy','Ακρίβεια AI κατά το προσωπικό')} · {score(scores.assistant?.correct,scores.assistant?.incorrect)}</p>
    <p>{t('Helpful AI answers','Χρήσιμες απαντήσεις AI')} · {score(scores.assistant?.helpful,scores.assistant?.unhelpful)}</p>
    <p>{t('Helpful human replies','Χρήσιμες απαντήσεις προσωπικού')} · {score(scores.agent?.helpful,scores.agent?.unhelpful)}</p>
    <details><summary>{labels.unanswered} · {scores.assistant?.unanswered||0} · {t('Recent issues','Πρόσφατα θέματα')}</summary>
     <p>{t('Review the conversation before proposing a correction. Only approved guidance can be published.','Ελέγξτε τη συνομιλία πριν προτείνετε διόρθωση. Δημοσιεύονται μόνο εγκεκριμένες οδηγίες.')}</p>
     {answers.gaps.map((gap:any,i:number)=><Link key={i} className="text-link" to={'/workspace/messages?tab=live&chat='+encodeURIComponent(gap.chat)}>
       {gap.at.slice(0,10)} · {labels[gap.topic]} · {labels[gap.reason]} ↗</Link>)}
    </details>
   </article>}
   <article><h3>{t('Possible duplicates','Πιθανές διπλές εγγραφές')}</h3>
    {['emails','devices'].map(key=>{
     const list=sections[key]?.value;
     return list&&<details key={key}><summary>{labels[key]} · {list.groups}</summary>
      <p>{t('Up to ten groups. Check ownership before making any change.','Έως δέκα ομάδες. Ελέγξτε την ιδιοκτησία πριν από αλλαγές.')}</p>
      {list.examples.map((row:any,i:number)=><div key={i}>{row.count} {t('matches','αντιστοιχίες')} · {Array.from(new Set<string>([row.first,row.last])).map((id,index)=>
       <Link key={id} className="text-link" to={'/workspace/customers/'+encodeURIComponent(id)+'?section='+(key==='devices'?'tools':'business')}>
        {t('Account','Λογαριασμός')} {index+1} ↗</Link>)}</div>)}
     </details>;
    })}
   </article>
   {data&&<article><h3>{t('Published products','Δημοσιευμένα προϊόντα')} · {data.published}</h3>
    <p>{t('Missing title, description, SEO or image text','Ελλιπής τίτλος, περιγραφή, SEO ή κείμενο εικόνας')} · EN {data.en} · EL {data.el}</p>
    <p>{t('Missing image','Χωρίς εικόνα')} · {data.image} · {t('Missing URL slug','Χωρίς διαδρομή URL')} · {data.slug}</p>
    <Link className="text-link" to="/workspace/shop/products">{t('Review products','Έλεγχος προϊόντων')} ↗</Link></article>}
   {sections.staff?.value&&<details><summary>{labels.staff} · {t('30 days','30 ημέρες')}</summary>
    {sections.staff.value.map((row:any,i:number)=><p key={i}>{row.name} · {row.actions} {t('audit events','συμβάντα ελέγχου')} · {row.latest.slice(0,10)}</p>)}
   </details>}
  </>}
 </section>;
}
