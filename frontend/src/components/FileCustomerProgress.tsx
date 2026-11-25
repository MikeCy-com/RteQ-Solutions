import React from 'react';
import {CheckCircle2,Clock3,FileCheck2,FileCog,FileUp,ShieldCheck} from 'lucide-react';
import '../file-customer-progress.css';
import FileProcessingVisual from './FileProcessingVisual';

type Props={progress?:any;items?:any[];language:string;stale?:boolean};
const labels:any={
 en:{awaiting_upload:'Upload your original file',upload_received:'File uploaded — awaiting submission',
 received:'File received by RTEQ',received_by_technician:'File received by technician',
 processing:'Your file is being processed',revision_processing:'Your free revision is being processed',quality_check:'Final quality checks',
 additional_review:'Additional technical review',ready:'Order completed · File ready for download',cancelled:'Order cancelled',
 step1:'Received',step2:'Processing',step3:'Quality check',step4:'Ready',
 delivery:'Estimated delivery window',confirming:'Our team is confirming the delivery estimate.',
 delayed:'The original estimate needs updating. Our team is reviewing the schedule.',
 reviewing:'Delivery timing is being reviewed.',not_submitted:'Submit your file request to receive an estimate.',
 no_guarantee:'This is an estimate based on completed service history, not a guaranteed delivery time.',
 processing_for:'Service being processed',check:'We will notify you when your file is ready.'},
 el:{awaiting_upload:'Ανεβάστε το αρχικό σας αρχείο',upload_received:'Το αρχείο ανέβηκε — αναμένει υποβολή',
 received:'Το αρχείο παραλήφθηκε από το RTEQ',received_by_technician:'Το αρχείο παραλήφθηκε από τεχνικό',
 processing:'Το αρχείο σας βρίσκεται υπό επεξεργασία',revision_processing:'Η δωρεάν διόρθωσή σας βρίσκεται υπό επεξεργασία',quality_check:'Τελικός έλεγχος ποιότητας',
 additional_review:'Πρόσθετος τεχνικός έλεγχος',ready:'Η παραγγελία ολοκληρώθηκε · Το αρχείο είναι έτοιμο για λήψη',
 cancelled:'Η παραγγελία ακυρώθηκε',step1:'Παραλαβή',step2:'Επεξεργασία',step3:'Έλεγχος',step4:'Έτοιμο',
 delivery:'Εκτιμώμενο χρονικό παράθυρο παράδοσης',confirming:'Η ομάδα μας επιβεβαιώνει τον εκτιμώμενο χρόνο παράδοσης.',
 delayed:'Ο αρχικός χρόνος χρειάζεται ενημέρωση. Η ομάδα μας ελέγχει το πρόγραμμα.',
 reviewing:'Ο χρόνος παράδοσης βρίσκεται υπό επανεξέταση.',
 not_submitted:'Υποβάλετε το αίτημα για να λάβετε εκτίμηση.',
 no_guarantee:'Η εκτίμηση βασίζεται σε ιστορικές ολοκληρωμένες εργασίες και δεν είναι εγγυημένος χρόνος παράδοσης.',
 processing_for:'Υπηρεσία υπό επεξεργασία',check:'Θα σας ενημερώσουμε όταν το αρχείο είναι έτοιμο.'}
};
export default function FileCustomerProgress({progress,items=[],language,stale=false}:Props){
 if(!progress)return null;
 const text=labels[language==='el'?'el':'en'];
 const stage=progress.stage||'awaiting_upload';
 const done=stage==='ready';
 const cancelled=stage==='cancelled';
 const current=stage==='quality_check'?2:done?3:['processing','revision_processing','additional_review'].includes(stage)?1:0;
 const eta=progress.delivery||{};
 const format=(value:string)=>new Date(value).toLocaleString(language==='el'?'el-CY':'en-GB',{
  day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'
 });
 const showWindow=!stale&&eta.status==='estimated'&&eta.estimated_by&&eta.estimated_from
  &&!Number.isNaN(Date.parse(eta.estimated_by))&&!Number.isNaN(Date.parse(eta.estimated_from));
 const names=items.filter(item=>!['cancelled','fulfilled'].includes(item.state)).map(item=>item.name?.[language]||item.name?.en||'').filter(Boolean).slice(0,4);
 const steps=[{icon:FileUp,label:text.step1},{icon:FileCog,label:text.step2},
  {icon:ShieldCheck,label:text.step3},{icon:FileCheck2,label:text.step4}];
 return <><FileProcessingVisual stage={stage} language={language} stale={stale}/><section className="file-customer-progress" data-testid="file-customer-progress">
  <header><h2>{text[stage]||text.received}</h2><p>{text.check}</p></header>
  {!cancelled&&<ol aria-label={language==='el'?'Πρόοδος αρχείου':'File progress'} className="file-customer-steps">
   {steps.map((step,index)=>{const Icon=step.icon;return <li key={step.label} className={index<=current?'is-completed':''} aria-current={index===current?'step':undefined}>
    <span className="file-customer-step-icon">{index<current||done?<CheckCircle2 size={17}/>:<Icon size={17}/>}</span>
    <span>{step.label}</span></li>;})}
  </ol>}
  {names.length>0&&['processing','revision_processing','received_by_technician','additional_review','quality_check'].includes(stage)&&
   <p className="file-customer-services"><strong>{text.processing_for}:</strong> {names.join(' · ')}</p>}
  {!done&&!cancelled&&<div className="file-customer-eta" data-testid="file-customer-delivery-estimate">
   <Clock3 size={19}/><div><strong>{text.delivery}</strong>
    {showWindow?<><p data-testid="delivery-window">{format(eta.estimated_from)} – {format(eta.estimated_by)}</p>
     <small>{text.no_guarantee}</small></>:<p>{stale?(language==='el'?'Αδυναμία επιβεβαίωσης τρέχουσας κατάστασης.':'Current status could not be verified.'):eta.status==='needs_update'?text.delayed:
      eta.status==='being_reviewed'?text.reviewing:
      eta.status==='not_submitted'?text.not_submitted:text.confirming}</p>}
   </div></div>}
 </section></>;
}
