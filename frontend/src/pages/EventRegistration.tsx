import React,{useEffect,useState} from 'react';
import {Link,useParams,useSearchParams} from 'react-router-dom';
import {publicApi} from '../api';
import {useApp} from '../context';
import '../editorial-pages.css';

type Session={id:string;starts_at:string;ends_at?:string;location:{en?:string;el?:string};capacity?:number};
type EventDetails={event_id:string;title:{en?:string;el?:string};description:{en?:string;el?:string};status:string;sessions:Session[]};

const locationKey=(session:Session)=>session.location?.en||session.location?.el||session.id;

export default function EventRegistration(){
 const {slug}=useParams();
 const [searchParams]=useSearchParams();
 const requestedSession=searchParams.get('session')||'';
 const {language}=useApp();
 const [event,setEvent]=useState<EventDetails|null>(null);
 const [loading,setLoading]=useState(true);
 const [error,setError]=useState('');
 const [submitted,setSubmitted]=useState(false);
 const [selectedLocation,setSelectedLocation]=useState('');
 const [busy,setBusy]=useState(false);
 const [form,setForm]=useState({full_name:'',email:'',phone:'',business_name:'',session_id:'',marketing_opt_in:false,privacy_accepted:false});
 const greek=language==='el';
 const local=(value:{en?:string;el?:string}|undefined)=>value?.[greek?'el':'en']||value?.en||value?.el||'';
 const locations=Array.from(new Set((event?.sessions||[]).map(locationKey)));
 const availableSessions=(event?.sessions||[]).filter(s=>locationKey(s)===selectedLocation).sort((a,b)=>a.starts_at.localeCompare(b.starts_at));
 useEffect(()=>{
   let active=true;setLoading(true);setError('');
   publicApi<EventDetails>('/public/events/'+encodeURIComponent(slug||'')+'/registration')
     .then(data=>{if(active){setEvent(data);const requested=data.sessions.find(s=>s.id===requestedSession);const initial=requested||(data.sessions.length===1?data.sessions[0]:undefined);setSelectedLocation(initial?locationKey(initial):'');setForm(previous=>({...previous,session_id:initial?.id||''}));}})
     .catch(err=>{if(active)setError(err.message||'Unable to load event');})
     .finally(()=>{if(active)setLoading(false);});
   return()=>{active=false;};
 },[slug,requestedSession]);
 const submit=async(e:React.FormEvent)=>{
   e.preventDefault();setBusy(true);setError('');
   try{
     await publicApi('/public/events/'+encodeURIComponent(slug||'')+'/registration','POST',form);
     setSubmitted(true);
   }catch(err:any){setError(err.message||'Registration failed.');}
   finally{setBusy(false);}
 };
 const date=(value:string)=>{try{return new Intl.DateTimeFormat(greek?'el-CY':'en-CY',{dateStyle:'full',timeStyle:'short',timeZone:'Europe/Nicosia'}).format(new Date(value));}catch{return value;}};
 return <main className="event-register-page" style={{maxWidth:780,margin:'0 auto',padding:'64px 20px 96px'}}>
   <p className="eyebrow">RTEQ SOLUTIONS · {greek?'ΕΓΓΡΑΦΗ ΕΚΔΗΛΩΣΗΣ':'EVENT REGISTRATION'}</p>
   {loading?<p role="status">{greek?'Φόρτωση…':'Loading…'}</p>:event?<>
     <h1>{local(event.title)}</h1><p>{local(event.description)}</p>
     {submitted?<section role="status" className="contact-success">
       <h2>{greek?'Η εγγραφή σας καταχωρήθηκε':'Registration received'}</h2>
       <p>{greek?'Ευχαριστούμε για το ενδιαφέρον σας.':'Thank you for registering.'}</p>
       <Link to={greek?'/el/events':'/events'}>{greek?'Πίσω στις εκδηλώσεις':'Back to events'}</Link>
     </section>:event.status!=='scheduled'?<p>{greek?'Οι εγγραφές δεν είναι διαθέσιμες.':'Registration is unavailable.'}</p>:
     <form onSubmit={submit} className="public-contact-form" data-testid="event-registration-form" style={{maxWidth:'100%'}}>
       <label>{greek?'Ονοματεπώνυμο':'Full name'} *<input required minLength={2} maxLength={160} autoComplete="name" value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})}/></label>
       <label>Email *<input required type="email" autoComplete="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
       <label>{greek?'Τηλέφωνο':'Phone'} *<input required type="tel" minLength={5} maxLength={40} autoComplete="tel" value={form.phone} onChange={e=>setForm({...form,phone:e.target.value})}/></label>
       <label>{greek?'Επωνυμία επιχείρησης (προαιρετικά)':'Business name (optional)'}<input maxLength={180} value={form.business_name} onChange={e=>setForm({...form,business_name:e.target.value})}/></label>
       {event.sessions.length===1?<div className="event-registration-single-session" data-testid="event-selected-session">
         <strong>{local(event.sessions[0].location)}</strong>
         <p>{date(event.sessions[0].starts_at)}</p>
       </div>:<div className="event-registration-schedule" data-testid="event-registration-schedule">
         <label>{greek?'1. Επιλέξτε τοποθεσία':'1. Choose a location'} *
           <select required data-testid="event-location-choice" value={selectedLocation} onChange={e=>{setSelectedLocation(e.target.value);setForm(previous=>({...previous,session_id:''}));}}>
             <option value="">{greek?'Επιλέξτε τοποθεσία':'Select location'}</option>
             {locations.map(key=><option key={key} value={key}>{local(event.sessions.find(s=>locationKey(s)===key)?.location)}</option>)}
           </select>
         </label>
         <label>{greek?'2. Επιλέξτε ημερομηνία και ώρα':'2. Choose date and time'} *
           <select required data-testid="event-time-choice" disabled={!selectedLocation} value={form.session_id} onChange={e=>setForm(previous=>({...previous,session_id:e.target.value}))}>
             <option value="">{greek?'Επιλέξτε διαθέσιμη ώρα':'Select a time'}</option>
             {availableSessions.map(session=><option key={session.id} value={session.id}>{date(session.starts_at)}{session.ends_at?' – '+new Intl.DateTimeFormat(greek?'el-CY':'en-CY',{timeStyle:'short',timeZone:'Europe/Nicosia'}).format(new Date(session.ends_at)):''}</option>)}
           </select>
         </label>
       </div>}
       <label style={{display:'flex',gap:10,alignItems:'start'}}>
         <input type="checkbox" required checked={form.privacy_accepted} onChange={e=>setForm({...form,privacy_accepted:e.target.checked})}/>
         <span>{greek?'Αποδέχομαι την επεξεργασία των στοιχείων μου για τη διαχείριση της εγγραφής.':'I agree to the processing of my details to manage my registration.'} <Link to={greek?'/el/privacy-policy':'/privacy-policy'}>{greek?'Πολιτική απορρήτου':'Privacy policy'}</Link></span>
       </label>
       <label style={{display:'flex',gap:10,alignItems:'start'}}>
         <input type="checkbox" checked={form.marketing_opt_in} onChange={e=>setForm({...form,marketing_opt_in:e.target.checked})}/>
         <span>{greek?'Επιθυμώ να λαμβάνω προσφορές και ενημερώσεις μάρκετινγκ.':'I would like to receive promotional offers and marketing updates.'}</span>
       </label>
       {error&&<p role="alert" style={{color:'var(--error-color, #c33)'}}>{error}</p>}
       <button className="btn" type="submit" disabled={busy}>{busy?(greek?'Αποστολή…':'Submitting…'):(greek?'Εγγραφή στην εκδήλωση':'Register for event')}</button>
     </form>}
   </>:<p role="alert">{error||'Event not found.'}</p>}
 </main>;
}
