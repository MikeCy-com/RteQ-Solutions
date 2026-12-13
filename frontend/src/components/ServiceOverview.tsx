import React from 'react';
import ServiceIllustration from './ServiceIllustration';
import './ServiceOverview.css';

type Props={kind:'support'|'remote';language:string;canCreate:boolean;children?:React.ReactNode};

export default function ServiceOverview({kind,language,canCreate,children}:Props){
 const tr=(en:string,el:string)=>language==='el'?el:en;
 const remote=kind==='remote';
 return <section className="service-overview" data-testid={kind+'-overview'}>
  <div>
   <h2>{remote?tr('You control access','Εσείς ελέγχετε την πρόσβαση'):tr('Get help with your tool','Βοήθεια για το εργαλείο σας')}</h2>
   <p>{remote?
    tr('Live TeamViewer access is disabled. A request or consent does not start a connection.',
       'Η ζωντανή πρόσβαση TeamViewer είναι ανενεργή. Το αίτημα ή η συναίνεση δεν ξεκινά σύνδεση.'):
    tr('Open a request to read replies, send attachments and follow progress.',
       'Ανοίξτε ένα αίτημα για να δείτε απαντήσεις, να στείλετε συνημμένα και να παρακολουθήσετε την πορεία του.')}</p>
   {canCreate&&<ol>{(remote?[
    tr('Choose an open ticket','Επιλέξτε ανοικτό αίτημα'),tr('Select a device','Επιλέξτε συσκευή'),tr('Review consent','Ελέγξτε τη συναίνεση')
   ]:[
    tr('Choose your tool','Επιλέξτε εργαλείο'),tr('Check your licence','Έλεγχος άδειας'),tr('Describe the issue','Περιγράψτε το πρόβλημα')
   ]).map((text,index)=><li key={index}><span>{index+1}</span>{text}</li>)}</ol>}
   {children}
  </div>
  <ServiceIllustration kind={kind}/>
 </section>;
}
