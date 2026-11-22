import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {publicApi} from '../api';
import {useApp} from '../context';
export default function AppointmentRequest(){
 const{language}=useApp();const el=language==='el';
 const [form,setForm]=useState({name:'',email:'',phone:'',business_name:'',requested_at:'',location:'',purpose:'',privacy_accepted:false,marketing_consent:false});
 const [done,setDone]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const edit=(key:string,value:any)=>setForm(v=>({...v,[key]:value}));
 const submit=async(e:React.FormEvent)=>{
  e.preventDefault();setError('');setBusy(true);
  try{await publicApi('/public/appointment-requests','POST',{...form,requested_at:new Date(form.requested_at).toISOString()});setDone(true);}
  catch(e:any){setError(e.message||'Unable to send your request.')}
  finally{setBusy(false)}
 };
 return <main className="public-expansion-page contact-redesign" style={{padding:24}}>
 <Link to="/contact">← {el?'Επικοινωνία':'Contact'}</Link>
 <h1>{el?'Αίτημα ραντεβού':'Request an appointment'}</h1>
 <p>{el?'Η ώρα θα επιβεβαιωθεί από την ομάδα μας.':'Your requested time is not booked until our team confirms it.'}</p>
 {done?<p role="status">{el?'Το αίτημά σας υποβλήθηκε.':'Your request was received.'}</p>:
 <form onSubmit={submit} style={{display:'grid',gap:14,maxWidth:540}}>
 <label>{el?'Ονοματεπώνυμο':'Full name'} *<input required minLength={2} value={form.name} onChange={e=>edit('name',e.target.value)}/></label>
 <label>Email *<input required type="email" value={form.email} onChange={e=>edit('email',e.target.value)}/></label>
 <label>{el?'Τηλέφωνο':'Phone'} *<input required minLength={7} value={form.phone} onChange={e=>edit('phone',e.target.value)}/></label>
 <label>{el?'Επωνυμία επιχείρησης (προαιρετικό)':'Business name (optional)'}<input value={form.business_name} onChange={e=>edit('business_name',e.target.value)}/></label>
 <label>{el?'Προτεινόμενη ημερομηνία και ώρα':'Requested date and time'} *<input type="datetime-local" required value={form.requested_at} onChange={e=>edit('requested_at',e.target.value)}/></label>
 <label>{el?'Τοποθεσία':'Location'} *<input required minLength={2} value={form.location} onChange={e=>edit('location',e.target.value)}/></label>
 <label>{el?'Σκοπός ραντεβού':'Purpose'} *<textarea required minLength={5} maxLength={2000} value={form.purpose} onChange={e=>edit('purpose',e.target.value)}/></label>
 <label><input type="checkbox" required checked={form.privacy_accepted} onChange={e=>edit('privacy_accepted',e.target.checked)}/> {el?'Αποδέχομαι την επεξεργασία των στοιχείων για το αίτημά μου.':'I acknowledge processing of my details for this request.'} *</label>
 <label><input type="checkbox" checked={form.marketing_consent} onChange={e=>edit('marketing_consent',e.target.checked)}/> {el?'Επιθυμώ να λαμβάνω προωθητικές ενημερώσεις.':'I would like to receive marketing updates.'}</label>
 <button className="ref-button orange" type="submit" disabled={busy}>{el?'Αποστολή αιτήματος':'Send appointment request'}</button>
 </form>}
 {error&&<p role="alert">{error}</p>}
 </main>;
}
