import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {publicApi} from '../api';
import '../editorial-pages.css';

export default function MarketingConsentPage({mode}:{mode:'confirm'|'unsubscribe'}){
 const {language}=useApp(),el=language==='el';
 const [token]=useState(()=>typeof window==='undefined'?'':new URLSearchParams(window.location.hash.replace(/^#/, '')).get('token')||'');
 const [state,setState]=useState<'ready'|'saving'|'done'|'error'>('ready');
 const [error,setError]=useState('');
 useEffect(()=>{
  if(typeof window!=='undefined'&&window.location.hash){
   window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search);
  }
 },[]);
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();if(!token||state==='saving')return;
  setState('saving');setError('');
  try{await publicApi('/public/marketing/'+(mode==='confirm'?'confirm':'unsubscribe'),'POST',{token});setState('done');}
  catch(exc:any){setError(exc.message||'Unable to update your preference');setState('error');}
 };
 const title=mode==='confirm'?(el?'Επιβεβαίωση επιλογής ενημερώσεων':'Confirm your email preference'):(el?'Διακοπή ενημερώσεων':'Unsubscribe from marketing');
 const description=mode==='confirm'
  ?(el?'Η εγγραφή σε εκδήλωση δεν ενεργοποιεί αυτομάτως τη λήψη διαφημιστικών ενημερώσεων. Επιβεβαιώστε μόνο εάν επιθυμείτε να λαμβάνετε ενημερώσεις από την RTEQ.':'Event registration alone does not subscribe you to marketing. Confirm only if you want optional RTEQ updates.')
  :(el?'Μπορείτε να αποσύρετε τη συγκατάθεσή σας για προωθητικά μηνύματα.':'You can withdraw your permission for promotional messages at any time.');
 return <main className="public-expansion-page marketing-consent-page">
  <article className="marketing-consent-panel">
   <span className="ref-eyebrow">RTEQ · {el?'ΠΡΟΤΙΜΗΣΕΙΣ':'PREFERENCES'}</span>
   <h1>{title}</h1><p>{description}</p>
   {!token?<p role="alert">{el?'Ο σύνδεσμος δεν περιέχει κωδικό επιβεβαίωσης.':'This link has no verification token.'}</p>:
    state==='done'?<div role="status"><h2>{mode==='confirm'?(el?'Η επιλογή σας επιβεβαιώθηκε.':'Your preference is confirmed.'):(el?'Η διαγραφή ολοκληρώθηκε.':'You have been unsubscribed.')}</h2><p>{el?'Η αποστολή προωθητικών μηνυμάτων παραμένει απενεργοποιημένη μέχρι την έγκριση της υπηρεσίας.':'Promotional sending remains disabled until the service is separately approved.'}</p></div>:
    <form onSubmit={submit}>
     {error&&<p role="alert">{error}</p>}
     <button type="submit" className="event-editorial-cta" disabled={state==='saving'}>{state==='saving'?(el?'Αποθήκευση…':'Saving…'):mode==='confirm'?(el?'Επιβεβαίωση προαιρετικών ενημερώσεων':'Confirm optional updates'):(el?'Διακοπή προωθητικών μηνυμάτων':'Unsubscribe')}</button>
    </form>}
   <Link to={el?'/el':'/'}>{el?'Επιστροφή στην αρχική':'Return to homepage'}</Link>
  </article>
 </main>;
}
