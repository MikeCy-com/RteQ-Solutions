import React,{useState} from 'react';
import {useParams,Link} from 'react-router-dom';
import {useApp} from '../context';
import {publicApi} from '../api';
import {useResourceEffect} from '../hooks';
import '../public-expansion.css';

export default function EventRegister(){
 const {slug=''}=useParams();
 const {language}=useApp();
 const el=language==='el';
 const [details,setDetails]=useState<any>(null);
 const [error,setError]=useState('');
 const [success,setSuccess]=useState(false);
 const [busy,setBusy]=useState(false);
 const [form,setForm]=useState({name:'',email:'',phone:'',business_name:'',slot_id:'',privacy_accepted:false,marketing_consent:false});
 useResourceEffect(()=>{
  publicApi('/public/events/'+encodeURIComponent(slug)+'/registration').then((data:any)=>{
   setDetails(data);setForm(v=>({...v,slot_id:data.slots?.[0]?.id||''}));
  }).catch((e:any)=>setError(e?.message||'Registration unavailable'));
 },[slug]);
 const title=(field:any)=>typeof field==='string'?field:(field?.[language]||field?.en||'');
 async function submit(e:React.FormEvent){
  e.preventDefault();setError('');setBusy(true);
  try{
   await publicApi('/public/events/'+encodeURIComponent(slug)+'/registration','POST',form);
   setSuccess(true);
  }catch(e:any){setError(e?.message||(el?'Η εγγραφή απέτυχε.':'Registration failed.'))}
  finally{setBusy(false)}
 }
 if(success)return <main className="public-expansion-page event-detail-page"><h1>{el?'Η εγγραφή ολοκληρώθηκε':'Registration received'}</h1><p>{el?'Ευχαριστούμε για την εγγραφή σας.':'Thank you for registering.'}</p><Link to="/events">{el?'Όλες οι εκδηλώσεις':'All events'}</Link></main>;
 return <main className="public-expansion-page event-detail-page">
 <Link to={'/events/'+encodeURIComponent(slug)}>{el?'Πίσω στην εκδήλωση':'Back to event'}</Link>
 <h1>{el?'Εγγραφή εκδήλωσης':'Event registration'}</h1>
 {details&&<><h2>{title(details.title)}</h2><form onSubmit={submit} className="event-registration-form" style={{maxWidth:560,display:'grid',gap:16}}>
 <label>{el?'Ονοματεπώνυμο':'Full name'} *<input required maxLength={120} value={form.name} onChange={e=>setForm(v=>({...v,name:e.target.value}))}/></label>
 <label>Email *<input required type="email" value={form.email} onChange={e=>setForm(v=>({...v,email:e.target.value}))}/></label>
 <label>{el?'Τηλέφωνο':'Phone'} *<input required type="tel" minLength={7} value={form.phone} onChange={e=>setForm(v=>({...v,phone:e.target.value}))}/></label>
 <label>{el?'Επιχείρηση (προαιρετικό)':'Business name (optional)'}<input maxLength={180} value={form.business_name} onChange={e=>setForm(v=>({...v,business_name:e.target.value}))}/></label>
 {details.slots?.length>1?<label>{el?'Τοποθεσία και ώρα':'Location and time'} *<select value={form.slot_id} required onChange={e=>setForm(v=>({...v,slot_id:e.target.value}))}>
 {details.slots.map((s:any)=><option value={s.id} key={s.id}>{title(s.location)} — {new Date(s.starts_at).toLocaleString(el?'el-CY':'en-GB')}</option>)}
 </select></label>:<p>{title(details.slots?.[0]?.location)} — {details.slots?.[0]?.starts_at&&new Date(details.slots[0].starts_at).toLocaleString(el?'el-CY':'en-GB')}</p>}
 <label><input type="checkbox" checked={form.privacy_accepted} required onChange={e=>setForm(v=>({...v,privacy_accepted:e.target.checked}))}/> {el?'Αποδέχομαι την επεξεργασία στοιχείων για την εγγραφή.':'I acknowledge processing of my details for registration.'} *</label>
 <label><input type="checkbox" checked={form.marketing_consent} onChange={e=>setForm(v=>({...v,marketing_consent:e.target.checked}))}/> {el?'Επιθυμώ να λαμβάνω προωθητικές προσφορές.':'I would like to receive marketing offers.'}</label>
 <button className="ref-button orange" type="submit" disabled={busy}>{busy?(el?'Υποβολή...':'Submitting...'):(el?'Ολοκλήρωση εγγραφής':'Complete registration')}</button>
 </form></>}
 {error&&<p role="alert">{error}</p>}
 </main>;
}
