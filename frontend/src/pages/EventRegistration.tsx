import React,{useEffect,useState} from 'react';
import {Link,useParams,useSearchParams} from 'react-router-dom';
import {publicApi} from '../api';
import {useApp} from '../context';
import '../editorial-pages.css';
import {EventSlot,initialSlot} from '../event-registration-choices';
import EventBookingChoices from '../components/EventBookingChoices';
import './EventRegistration.css';
import {ArrowLeft,ArrowRight,CalendarDays,MapPin,ShieldCheck,CheckCircle2} from 'lucide-react';

type Session=EventSlot;
type EventDetails={event_id:string;title:{en?:string;el?:string};description:{en?:string;el?:string};status:string;sessions:Session[]};

export default function EventRegistration(){
 const {slug}=useParams();
 const [searchParams]=useSearchParams();
 const requestedSession=searchParams.get('session')||'';
 const {language}=useApp();
 const [event,setEvent]=useState<EventDetails|null>(null);
 const [loading,setLoading]=useState(true);
 const [error,setError]=useState('');
 const [submitted,setSubmitted]=useState(false);
 const [marketingConfirmationQueued,setMarketingConfirmationQueued]=useState(false);
 const [alreadyRegistered,setAlreadyRegistered]=useState(false);
 const [busy,setBusy]=useState(false);
 const [form,setForm]=useState({full_name:'',email:'',phone:'',business_name:'',session_id:'',marketing_opt_in:false,privacy_accepted:false});
 const greek=language==='el';
 const local=(value:{en?:string;el?:string}|undefined)=>value?.[greek?'el':'en']||value?.en||value?.el||'';
 useEffect(()=>{
   let active=true;setLoading(true);setError('');setEvent(null);setSubmitted(false);
   publicApi<EventDetails>('/public/events/'+encodeURIComponent(slug||'')+'/registration')
     .then(data=>{if(active){setEvent(data);const initial=initialSlot(data.sessions.filter(s=>Date.parse(s.starts_at)>Date.now()),requestedSession);setForm(previous=>({...previous,session_id:initial?.id||''}));}})
     .catch(err=>{if(active)setError(err.message||'Unable to load event');})
     .finally(()=>{if(active)setLoading(false);});
   return()=>{active=false;};
 },[slug,requestedSession]);
 const submit=async(e:React.FormEvent)=>{
   e.preventDefault();if(!form.session_id)return;setBusy(true);setError('');
   try{
     const result=await publicApi<{marketing_confirmation_queued?:boolean;already_registered?:boolean}>('/public/events/'+encodeURIComponent(slug||'')+'/registration','POST',{...form,language:greek?'el':'en'});
     setMarketingConfirmationQueued(Boolean(result.marketing_confirmation_queued));
     setAlreadyRegistered(Boolean(result.already_registered));
     setSubmitted(true);
   }catch(err:any){setError(err.message||'Registration failed.');}
   finally{setBusy(false);}
 };
 const date=(value:string)=>{try{return new Intl.DateTimeFormat(greek?'el-CY':'en-CY',{dateStyle:'full',timeStyle:'short',timeZone:'Europe/Nicosia'}).format(new Date(value));}catch{return value;}};
 return <main className="event-register-page">
   <Link className="event-register-back" to={greek?'/el/events':'/events'}><ArrowLeft size={16}/>{greek?'Πίσω στις εκδηλώσεις':'Back to events'}</Link>
   {loading?<p role="status">{greek?'Φόρτωση…':'Loading…'}</p>:event?<>
    <div className="event-register-layout">
     <aside className="event-register-summary">
      <div className="event-register-brand">RTEQ<span> / EVENTS</span></div>
      <span className="event-register-kicker">{greek?'ΓΝΩΣΗ. ΣΥΝΔΕΣΗ. ΕΞΕΛΙΞΗ.':'LEARN. CONNECT. MOVE FORWARD.'}</span>
      <h1>{local(event.title)}</h1><p className="event-register-description">{local(event.description)}</p>
      <div className="event-register-facts">
       <div><CalendarDays size={20}/><span><small>{greek?'Η ΕΚΔΗΛΩΣΗ':'EVENT SCHEDULE'}</small>{event.sessions.length>1?(greek?'Επιλέξτε την ημέρα και ώρα σας':'Choose your date and time'):event.sessions[0]?date(event.sessions[0].starts_at):''}</span></div>
       <div><MapPin size={20}/><span><small>{greek?'ΤΟΠΟΘΕΣΙΑ':'LOCATION'}</small>{Array.from(new Set(event.sessions.map(s=>local(s.location)))).join(' · ')}</span></div>
      </div>
      <div className="event-register-note"><span className="event-register-note-line"/><p>{greek?'Η τεχνογνωσία ξεκινά με τη συμμετοχή σας.':'Your next step starts here.'}</p><span>RTEQ SOLUTIONS</span></div>
     </aside>
     <div className="event-register-panel">
     {submitted?<section role="status" className="contact-success">
       <CheckCircle2 size={40} aria-hidden="true"/>
       <h2>{greek?'Η εγγραφή σας καταχωρήθηκε':'Registration received'}</h2>
       <p>{alreadyRegistered?(greek?'Έχετε ήδη εγγραφεί. Επικοινωνήστε μαζί μας για αλλαγή του ραντεβού σας.':'You are already registered. Contact us to change your existing appointment.'):(greek?'Ευχαριστούμε για το ενδιαφέρον σας.':'Thank you for registering.')}</p>{!alreadyRegistered&&event.sessions.filter(s=>s.id===form.session_id).map(s=><p key={s.id}><strong>{local(s.location)}</strong><br/>{date(s.starts_at)}</p>)}
       {marketingConfirmationQueued&&<p>{greek?'Σας στείλαμε αίτημα επιβεβαίωσης email για προαιρετικές ενημερώσεις. Χωρίς την επιβεβαίωσή σας δεν ενεργοποιείται το marketing.':'An email verification request was queued for optional updates. Marketing consent is not active unless you confirm it.'}</p>}
       <Link to={greek?'/el/events':'/events'}>{greek?'Πίσω στις εκδηλώσεις':'Back to events'}</Link>
     </section>:event.status!=='scheduled'?<p>{greek?'Οι εγγραφές δεν είναι διαθέσιμες.':'Registration is unavailable.'}</p>:
     <form onSubmit={submit} className="public-contact-form" data-testid="event-registration-form">
       <header className="event-register-form-heading"><span className="event-register-kicker">{greek?'ΕΓΓΡΑΦΗ ΕΚΔΗΛΩΣΗΣ':'EVENT REGISTRATION'}</span><h2>{greek?'Κλείστε τη θέση σας.':'Reserve your place.'}</h2><p>{greek?'Τα στοιχεία σας και η ώρα που σας εξυπηρετεί.':'Your details. Your location. Your preferred time.'}</p></header>
       <div className="event-register-section-title"><span>01</span><h3>{greek?'Τα στοιχεία σας':'Your details'}</h3><small>{greek?'* Υποχρεωτικό':'* Required'}</small></div>
       <div className="event-register-fields">
       <label>{greek?'Ονοματεπώνυμο':'Full name'} *<input required minLength={2} maxLength={160} autoComplete="name" value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})}/></label>
       <label>Email *<input required type="email" autoComplete="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
       <label>{greek?'Τηλέφωνο':'Phone'} *<input required type="tel" minLength={5} maxLength={40} autoComplete="tel" value={form.phone} onChange={e=>setForm({...form,phone:e.target.value})}/></label>
       <label>{greek?'Επωνυμία επιχείρησης (προαιρετικά)':'Business name (optional)'}<input maxLength={180} value={form.business_name} onChange={e=>setForm({...form,business_name:e.target.value})}/></label>
       </div>
       <EventBookingChoices sessions={event.sessions} value={form.session_id} onChange={session_id=>setForm({...form,session_id})} greek={greek}/>
       <div className="event-register-consents"><label className="event-register-check">
         <input type="checkbox" required checked={form.privacy_accepted} onChange={e=>setForm({...form,privacy_accepted:e.target.checked})}/>
         <span>{greek?'Αποδέχομαι την επεξεργασία των στοιχείων μου για τη διαχείριση της εγγραφής.':'I agree to the processing of my details to manage my registration.'} <Link to={greek?'/el/privacy-policy':'/privacy-policy'}>{greek?'Πολιτική απορρήτου':'Privacy policy'}</Link></span>
       </label>
       <label className="event-register-check">
         <input type="checkbox" checked={form.marketing_opt_in} onChange={e=>setForm({...form,marketing_opt_in:e.target.checked})}/>
         <span>{greek?'Θέλω να λαμβάνω προαιρετικές εμπορικές ενημερώσεις. Θα χρειαστεί να επιβεβαιώσω το email μου πριν ενεργοποιηθεί αυτή η επιλογή.':'I would like optional promotional updates. I will need to verify my email before this choice is activated.'}</span>
       </label>
       </div>
       {error&&<p role="alert">{error}</p>}
       <button className="btn" type="submit" disabled={busy||!form.session_id}>{busy?(greek?'Αποστολή…':'Submitting…'):(greek?'Κράτηση θέσης':'Reserve my place')}<ArrowRight size={18}/></button>
       <p className="event-register-privacy"><ShieldCheck size={15}/>{greek?'Τα στοιχεία σας χρησιμοποιούνται για την εγγραφή σας.':'Your details are used to manage your registration.'}</p>
     </form>}
     </div>
    </div>
   </>:<p role="alert">{error||'Event not found.'}</p>}
 </main>;
}
