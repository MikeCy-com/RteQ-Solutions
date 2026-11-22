import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {publicApi} from '../api';
import {useApp} from '../context';

export default function AppointmentRequestPage(){
 const {language}=useApp();
 const el=language==='el';
 const [form,setForm]=useState({full_name:'',email:'',phone:'',business_name:'',requested_at:'',location:'',reason:'',privacy_accepted:false});
 const [error,setError]=useState('');
 const [submitted,setSubmitted]=useState(false);
 const [busy,setBusy]=useState(false);
 const submit=async(e:React.FormEvent)=>{
   e.preventDefault();setBusy(true);setError('');
   try{
     await publicApi('/public/appointment-requests','POST',{
       ...form,requested_at:new Date(form.requested_at).toISOString(),
     });
     setSubmitted(true);
   }catch(err:any){setError(err.message||'Unable to submit appointment request.');}
   finally{setBusy(false);}
 };
 return <main className="contact-page" style={{padding:'64px 20px',maxWidth:760,margin:'0 auto'}}>
   <span className="ref-eyebrow">RTEQ SOLUTIONS</span>
   <h1>{el?'Αίτημα ραντεβού':'Request an appointment'}</h1>
   <p>{el?'Επιλέξτε την ημερομηνία και την ώρα που σας εξυπηρετεί. Το ραντεβού θα επιβεβαιωθεί από την ομάδα μας.':'Choose a preferred date and time. Our team will confirm availability before your appointment is booked.'}</p>
   {submitted?<div role="status" className="contact-success"><h2>{el?'Το αίτημά σας καταχωρήθηκε':'Appointment request received'}</h2><p>{el?'Θα επικοινωνήσουμε μαζί σας για επιβεβαίωση.':'We will contact you to confirm your appointment.'}</p><Link to={el?'/el/contact':'/contact'}>{el?'Επιστροφή στην επικοινωνία':'Back to contact'}</Link></div>:
     <form className="public-contact-form" onSubmit={submit} data-testid="public-appointment-request">
       <label>{el?'Ονοματεπώνυμο':'Full name'} *<input required minLength={2} maxLength={160} autoComplete="name" value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})}/></label>
       <label>Email *<input required type="email" autoComplete="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
       <label>{el?'Τηλέφωνο':'Phone'} *<input required type="tel" minLength={5} maxLength={40} autoComplete="tel" value={form.phone} onChange={e=>setForm({...form,phone:e.target.value})}/></label>
       <label>{el?'Επιχείρηση (προαιρετικά)':'Business name (optional)'}<input maxLength={180} value={form.business_name} onChange={e=>setForm({...form,business_name:e.target.value})}/></label>
       <label>{el?'Προτεινόμενη ημερομηνία και ώρα':'Preferred date and time'} *<input required type="datetime-local" value={form.requested_at} onChange={e=>setForm({...form,requested_at:e.target.value})}/></label>
       <label>{el?'Προτεινόμενη τοποθεσία':'Preferred location'} *<input required minLength={2} maxLength={180} value={form.location} onChange={e=>setForm({...form,location:e.target.value})}/></label>
       <label>{el?'Λόγος επίσκεψης':'Reason for appointment'} *<textarea required minLength={5} maxLength={1000} value={form.reason} onChange={e=>setForm({...form,reason:e.target.value})}/></label>
       <label style={{display:'flex',gap:10,alignItems:'start'}}><input type="checkbox" checked={form.privacy_accepted} required onChange={e=>setForm({...form,privacy_accepted:e.target.checked})}/><span>{el?'Συμφωνώ με την επεξεργασία των στοιχείων μου για τον χειρισμό του αιτήματος.':'I agree to processing of my details to handle this request.'} <Link to={el?'/el/privacy-policy':'/privacy-policy'}>{el?'Πολιτική απορρήτου':'Privacy policy'}</Link></span></label>
       {error&&<p role="alert">{error}</p>}
       <button className="btn" disabled={busy} type="submit">{busy?(el?'Αποστολή…':'Submitting…'):(el?'Αποστολή αιτήματος':'Request appointment')}</button>
     </form>}
 </main>;
}
