import React,{useState} from 'react';
import {api} from '../api';
import {useResourceEffect} from '../hooks';

type Slot={id:string;location:string;starts_at:string;capacity:number|null};
const toLocal=(value:string)=>{
 if(!value)return '';
 const d=new Date(value);
 if(Number.isNaN(d.getTime()))return '';
 const local=new Date(d.getTime()-d.getTimezoneOffset()*60000);
 return local.toISOString().slice(0,16);
};
export default function EventRegistrationSettings({eventId}:{eventId:string}){
 const [enabled,setEnabled]=useState(true);
 const [slots,setSlots]=useState<Slot[]>([]);
 const [url,setUrl]=useState('');
 const [error,setError]=useState('');
 const [saved,setSaved]=useState('');
 const [busy,setBusy]=useState(false);
 useResourceEffect(()=>{
  api('/crm/event-settings/'+encodeURIComponent(eventId)).then((data:any)=>{
   setEnabled(data.enabled);setSlots((data.slots||[]).map((s:Slot)=>({...s,starts_at:toLocal(s.starts_at)})));
   setUrl(data.registration_url);
  }).catch((e:any)=>setError(e.message));
 },[eventId]);
 const edit=(idx:number,field:keyof Slot,value:any)=>setSlots(list=>list.map((s,i)=>i===idx?{...s,[field]:value}:s));
 const add=()=>setSlots(list=>[...list,{id:'session-'+Date.now().toString(36),location:'',starts_at:'',capacity:null}]);
 async function save(){
  setBusy(true);setError('');setSaved('');
  try{
   const payload={enabled,slots:slots.map(s=>({...s,starts_at:s.starts_at?new Date(s.starts_at).toISOString():'',capacity:s.capacity||null}))};
   const data:any=await api('/crm/event-settings/'+encodeURIComponent(eventId),'PUT',payload);
   setUrl(data.registration_url);setSaved('Registration settings saved.');
  }catch(e:any){setError(e.message)}finally{setBusy(false)}
 }
 return <section className="event-editor-fields" style={{display:'grid',gap:12}}>
 <h3>Event registration / Εγγραφές εκδήλωσης</h3>
 {url&&<p>Automatic registration link: <a href={url} target="_blank" rel="noreferrer">{window.location.origin+url}</a></p>}
 <label><input type="checkbox" checked={enabled} onChange={e=>setEnabled(e.target.checked)}/> Registrations enabled</label>
 <p>Leave sessions empty to use the event's main location and starting time.</p>
 {slots.map((s,i)=><div key={s.id} className="form-grid" style={{padding:12,border:'1px solid var(--border, #ccc)',borderRadius:8}}>
 <label>Location / Τοποθεσία<input value={s.location} onChange={e=>edit(i,'location',e.target.value)} required/></label>
 <label>Date and time / Ημερομηνία και ώρα<input type="datetime-local" value={s.starts_at} onChange={e=>edit(i,'starts_at',e.target.value)} required/></label>
 <label>Capacity (blank = unlimited)<input type="number" min="1" value={s.capacity??''} onChange={e=>edit(i,'capacity',e.target.value?Number(e.target.value):null)}/></label>
 <button type="button" onClick={()=>setSlots(list=>list.filter((_,j)=>i!==j))}>Remove session</button>
 </div>)}
 <div style={{display:'flex',gap:12}}><button type="button" onClick={add}>Add location/session</button>
 <button type="button" disabled={busy} onClick={save}>Save registration settings</button></div>
 {saved&&<p role="status">{saved}</p>}
 {error&&<p role="alert">{error}</p>}
 </section>;
}
