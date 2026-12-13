import React from 'react';
import {CheckCircle2,Headphones,MonitorUp,ShieldCheck,UserRoundCheck} from 'lucide-react';
import './RemoteJourney.css';

type Props={state:string;language:string;compact?:boolean;};
const completed=(state:string)=>['completed'].includes(state);
export default function RemoteJourney({state,language,compact=false}:Props){
 const el=language==='el',revoked=state==='revoked',done=completed(state);
 const steps=[
  {id:'requested',icon:<Headphones size={19}/>,en:'Request',el:'Αίτημα'},
  {id:'consent',icon:<ShieldCheck size={19}/>,en:'Consent',el:'Συναίνεση'},
  {id:'assigned',icon:<UserRoundCheck size={19}/>,en:'Technician',el:'Τεχνικός'},
  {id:'connect',icon:<MonitorUp size={19}/>,en:'Authorization',el:'Εξουσιοδότηση'},
 ];
 const index=revoked?-1:state==='awaiting_consent'?1:state==='ready'?2:state==='assigned'?3:
  ['authorized','connected'].includes(state)||done?4:0;
 return <div className={`remote-journey${compact?' remote-journey-compact':''}${revoked?' is-revoked':''}`} data-testid="remote-journey" aria-label={el?'Πρόοδος απομακρυσμένης υποστήριξης':'Remote support progress'}>
  <div className="remote-journey-steps">{steps.map((step,i)=><div key={step.id} aria-current={index===i?'step':undefined} className={`remote-journey-step${i<index?' is-done':''}${i===index?' is-current':''}`}>
   <span className="remote-journey-icon">{i<index||done?<CheckCircle2 size={19}/>:step.icon}</span>
   <small>{el?step.el:step.en}</small>
  </div>)}</div>
  {!compact&&<p className="remote-journey-caption" role="status">
   {revoked?(el?'Η συγκατάθεση ανακλήθηκε. Δεν επιτρέπεται νέα σύνδεση.':'Consent revoked. New connections are blocked.'):
    done?(el?'Η υποστήριξη ολοκληρώθηκε.':'Remote support completed.'):
    state==='awaiting_consent'?(el?'Ελέγξτε τη συσκευή και τον σκοπό πριν συμφωνήσετε.':'Review the device and purpose before giving consent.'):
    state==='ready'?(el?'Η συναίνεση δόθηκε. Περιμένουμε ανάθεση τεχνικού.':'Consent recorded. Waiting for a technician.'):
    state==='assigned'?(el?'Ο τεχνικός θα ζητήσει χρονικά περιορισμένη εξουσιοδότηση.':'Your technician will request time-limited authorization.'):
    state==='authorized'?(el?'Η εξουσιοδότηση καταχωρήθηκε. Η πραγματική σύνδεση TeamViewer δεν έχει ενεργοποιηθεί.':'Authorization recorded. Live TeamViewer connections are not yet enabled.'):
    (el?'Ακολουθήστε τις οδηγίες του τεχνικού.':'Follow your technician’s instructions.')}
  </p>}
 </div>;
}