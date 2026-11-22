import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {publicApi} from '../api';
import '../editorial-pages.css';

/** One-time customer action: rendering or link preview never accepts a changed booking. */
export default function EventScheduleResponse(){
 const {language}=useApp(),el=language==='el';
 const [token]=useState(()=>typeof window==='undefined'?'':new URLSearchParams(window.location.hash.replace(/^#/, '')).get('token')||'');
 const [state,setState]=useState<'ready'|'saving'|'accepted'|'declined'>('ready');
 const [error,setError]=useState('');
 useEffect(()=>{if(typeof window!=='undefined'&&window.location.hash){
  window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search);
 }},[]);
 const respond=async(decision:'accept'|'decline')=>{
  if(!token||state!=='ready')return;
  setState('saving');setError('');
  try{await publicApi('/public/events/schedule-response','POST',{token,decision});
   setState(decision==='accept'?'accepted':'declined');
  }catch(e:any){setState('ready');setError(e.message||'Unable to record your choice.');}
 };
 return <main className="public-expansion-page marketing-consent-page">
  <article className="marketing-consent-panel" data-testid="event-schedule-response">
   <span className="ref-eyebrow">RTEQ · {el?'ΕΚΔΗΛΩΣΕΙΣ':'EVENTS'}</span>
   <h1>{el?'Αλλαγή προγράμματος εκδήλωσης':'Event schedule change'}</h1>
   <p>{el?'Η εκδήλωση έχει αλλάξει. Αποδεχτείτε ή απορρίψτε τη νέα ώρα που αναφέρεται στο email σας.':'The event schedule has changed. Accept or decline the updated time described in your email.'}</p>
   {!token?<p role="alert">{el?'Μη έγκυρος σύνδεσμος.':'Invalid response link.'}</p>:
    state==='accepted'||state==='declined'?
      <div role="status"><h2>{state==='accepted'?(el?'Αποδεχτήκατε τη νέα ώρα.':'You accepted the new schedule.'):(el?'Απορρίψατε τη νέα ώρα.':'You declined the new schedule.')}</h2>
       <p>{el?'Η επιλογή σας καταχωρίστηκε. Δεν έχει αποσταλεί νέο email επιβεβαίωσης.':'Your response was recorded. No new confirmation email has been sent.'}</p></div>:
      <div>{error&&<p role="alert">{error}</p>}
       <div className="form-actions">
        <button type="button" className="event-editorial-cta" disabled={state==='saving'} onClick={()=>respond('accept')}>{el?'Αποδοχή νέας ώρας':'Accept new schedule'}</button>
        <button type="button" disabled={state==='saving'} onClick={()=>respond('decline')}>{el?'Απόρριψη':'Decline'}</button>
       </div>
      </div>}
   <Link to={el?'/el':'/'}>{el?'Επιστροφή στην αρχική':'Return to homepage'}</Link>
  </article>
 </main>;
}
