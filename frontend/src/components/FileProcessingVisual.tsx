import React from 'react';
import {CheckCheck, Cpu, FileCode2, ScanLine, ShieldCheck} from 'lucide-react';
import '../file-processing-visual.css';

type Stage='awaiting_upload'|'upload_received'|'received'|'received_by_technician'|
 'processing'|'revision_processing'|'quality_check'|'additional_review'|'ready'|'cancelled';
type Props={stage:Stage|string;language:string;orderNo?:string;stale?:boolean};

export default function FileProcessingVisual({stage,language,orderNo,stale=false}:Props){
 const greek=language==='el';
 const paused=stale||['awaiting_upload','upload_received','cancelled','additional_review'].includes(stage);
 const done=stage==='ready';
 const active=stage==='quality_check'?2:done?3:['processing','revision_processing'].includes(stage)?1:0;
 const labels=greek?['ΠΑΡΑΛΑΒΗ','ΤΕΧΝΙΚΗ ΕΠΕΞΕΡΓΑΣΙΑ','ΠΟΙΟΤΙΚΟΣ ΕΛΕΓΧΟΣ','ΟΛΟΚΛΗΡΩΣΗ']:
  ['RECEIVED','TECHNICAL PROCESSING','QUALITY CONTROL','COMPLETE'];
 const message=stale?(greek?'Η τρέχουσα κατάσταση δεν είναι διαθέσιμη. Δοκιμάστε ξανά.':'Live status temporarily unavailable. Please try again.'):
  stage==='awaiting_upload'?(greek?'Αναμονή αρχείου':'Awaiting your file'):
  stage==='upload_received'?(greek?'Το αρχείο ανέβηκε. Αναμένεται υποβολή.':'File uploaded. Submission is pending.'):
  stage==='received'?(greek?'Το αίτημα παραλήφθηκε':'Request received'):
  stage==='received_by_technician'?(greek?'Το αρχείο ανατέθηκε σε τεχνικό':'File assigned to technician'):
  stage==='processing'?(greek?'Το αρχείο βρίσκεται υπό τεχνική επεξεργασία':'Your file is in technical processing'):
  stage==='revision_processing'?(greek?'Γίνεται δωρεάν διόρθωση του αρχείου':'Your free file revision is being processed'):
  stage==='quality_check'?(greek?'Ο τελικός έλεγχος βρίσκεται σε εξέλιξη':'Final quality checks are underway'):
  stage==='additional_review'?(greek?'Απαιτείται πρόσθετη τεχνική εξέταση':'Additional technical review is underway'):
  stage==='ready'?(greek?'Το αρχείο παραδόθηκε. Η παραγγελία ολοκληρώθηκε.':'File delivered. Order completed and closed.'):
  stage==='cancelled'?(greek?'Η παραγγελία ακυρώθηκε':'Order cancelled'):
  (greek?'Η επεξεργασία συνεχίζεται':'File processing continues');
 const nodes=[{label:labels[0],icon:FileCode2},{label:labels[1],icon:Cpu},
  {label:labels[2],icon:ScanLine},{label:labels[3],icon:done?CheckCheck:ShieldCheck}];
 return <section className={'rteq-file-engine'+(paused?' is-paused':'')+(done?' is-done':'')+(stale?' is-stale':'')}
   data-testid="rteq-file-engine" data-stage={stage}
   aria-label={greek?'Κατάσταση επεξεργασίας αρχείου':'File processing status'}>
  <div className="rteq-file-engine-topline">
   <span className="rteq-file-engine-signal" aria-hidden="true"/>
   <span>RTEQ · {greek?'ΤΕΧΝΟΛΟΓΙΑ ΕΠΕΞΕΡΓΑΣΙΑΣ ΑΡΧΕΙΩΝ':'FILE PROCESSING ENGINE'}</span>
   <span className="rteq-file-engine-live">{stale?'OFFLINE':done?'COMPLETE':paused?'STANDBY':'ACTIVE'}</span>
  </div>
  <div className="rteq-file-engine-core" aria-hidden="true">
   {nodes.map((node,index)=>{const Icon=node.icon;return <React.Fragment key={node.label}>
    {index>0&&<div className={'rteq-file-engine-link'+(index<=active?' is-active':'')}>
     <span className="rteq-file-engine-packet first"/><span className="rteq-file-engine-packet second"/>
    </div>}
    <div className={'rteq-file-engine-node'+(index===active?' is-current':'')+(index<active?' is-finished':'')}>
     <Icon size={24} strokeWidth={1.8}/>
     <span>{String(index+1).padStart(2,'0')}</span>
    </div>
   </React.Fragment>;})}
  </div>
  <div className="rteq-file-engine-labels" aria-hidden="true">
   {labels.map((label,index)=><span key={label} className={index<=active?'is-active':''}>{label}</span>)}
  </div>
  <div className="rteq-file-engine-caption" role="status" aria-live="polite">
   <strong>{message}</strong>
   <small>{orderNo?orderNo+' · ':''}{greek?'Η κίνηση είναι ενδεικτική της κατάστασης, όχι ποσοστό ολοκλήρωσης.':'Animation represents the verified workflow stage, not a completion percentage.'}</small>
  </div>
 </section>;
}
