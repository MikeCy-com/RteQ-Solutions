import React,{useState} from 'react';
import {EventSession,EVENT_TIME_ZONE,sessionDay,sessionLocationKey} from '../event-booking';

export default function EventBookingChoices({sessions,value,onChange,greek}:{sessions:EventSession[];value:string;onChange:(id:string)=>void;greek:boolean}){
 const available=sessions.filter(s=>Number.isFinite(Date.parse(s.starts_at))&&Date.parse(s.starts_at)>Date.now()).sort((a,b)=>Date.parse(a.starts_at)-Date.parse(b.starts_at));
 const locations=Array.from(new Map(available.map(s=>[sessionLocationKey(s),s.location])).entries());
 const selected=available.find(s=>s.id===value);
 const [location,setLocation]=useState(selected?sessionLocationKey(selected):locations.length===1?locations[0][0]:'');
 const [day,setDay]=useState(selected?sessionDay(selected.starts_at):'');
 const atLocation=available.filter(s=>sessionLocationKey(s)===location);
 const days=Array.from(new Set(atLocation.map(s=>sessionDay(s.starts_at))));
 const currentDay=days.includes(day)?day:days.length===1?days[0]:'';
 const times=atLocation.filter(s=>sessionDay(s.starts_at)===currentDay);
 const format=(date:string,options:Intl.DateTimeFormatOptions)=>new Intl.DateTimeFormat(greek?'el-CY':'en-GB',{...options,timeZone:EVENT_TIME_ZONE}).format(new Date(date));
 return <fieldset className="event-booking-choices"><legend>{greek?'Επιλέξτε το ραντεβού σας':'Choose your appointment'}</legend>
 <p>{greek?'Οι ώρες εμφανίζονται σε ώρα Ελλάδας / Κύπρου.':'All times are shown in Greece / Cyprus time.'}</p>
 {!available.length?<p role="status">{greek?'Δεν υπάρχουν διαθέσιμες ώρες για αυτή την εκδήλωση.':'No upcoming appointment times are available for this event.'}</p>:<div className="event-booking-grid">
 <label>{greek?'Τοποθεσία':'Location'} *<select required aria-label={greek?'Τοποθεσία':'Location'} value={location} onChange={e=>{setLocation(e.target.value);setDay('');onChange('');}}><option value="">{greek?'Επιλέξτε τοποθεσία':'Select location'}</option>{locations.map(([key,loc])=><option key={key} value={key}>{loc[greek?'el':'en']||loc.en||loc.el}</option>)}</select></label>
 <label>{greek?'Ημερομηνία':'Date'} *<select required aria-label={greek?'Ημερομηνία':'Date'} disabled={!location} value={currentDay} onChange={e=>{setDay(e.target.value);onChange('');}}><option value="">{greek?'Επιλέξτε ημερομηνία':'Select date'}</option>{days.map(d=><option key={d} value={d}>{format(atLocation.find(s=>sessionDay(s.starts_at)===d)!.starts_at,{dateStyle:'long'})}</option>)}</select></label>
 <label>{greek?'Ώρα':'Time'} *<select required aria-label={greek?'Ώρα':'Time'} disabled={!currentDay} value={times.some(s=>s.id===value)?value:''} onChange={e=>onChange(e.target.value)}><option value="">{greek?'Επιλέξτε ώρα':'Select time'}</option>{times.map(s=><option key={s.id} value={s.id}>{format(s.starts_at,{timeStyle:'short'})}{s.ends_at?' – '+format(s.ends_at,{timeStyle:'short'}):''}</option>)}</select></label>
 </div>}
 </fieldset>;
}
