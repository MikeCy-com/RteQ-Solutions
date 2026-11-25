import React from 'react';
import {Plus,Trash2,Clock3,MapPin} from 'lucide-react';
import {LocationBlock,MAX_LOCATION_BLOCKS,scheduleSlots,newLocationBlock} from '../event-location-schedule';
import './EventLocationScheduleEditor.css';

type Props={blocks:LocationBlock[];onChange:(value:LocationBlock[])=>void;greek:boolean;primaryVenue:{en?:string;el?:string};primaryStart:string;primaryEnd?:string};

export default function EventLocationScheduleEditor({blocks,onChange,greek,primaryVenue,primaryStart,primaryEnd}:Props){
 const set=(index:number,patch:Partial<LocationBlock>)=>onChange(blocks.map((block,i)=>i===index?{...block,...patch}:block));
 const add=(copy?:LocationBlock)=>{
  if(blocks.length>=MAX_LOCATION_BLOCKS)return;
  const first=!blocks.length;
  let date=copy?.date||'';
  if(copy&&date){
   // "Another date here" should not initially conflict with the date copied.
   const nextDay=new Date(`${date}T12:00:00Z`);
   if(Number.isFinite(nextDay.getTime())){
    nextDay.setUTCDate(nextDay.getUTCDate()+1);
    date=nextDay.toISOString().slice(0,10);
   }
  }
  let from=copy?.from||'09:00';
  let to=copy?.to||'10:00';
  if(first&&primaryStart){
   const [d,t]=primaryStart.split('T');
   if(d&&t){
    date=d;from=t.slice(0,5);
    const [endDate,endTime]=primaryEnd?.split('T')||[];
    const hour=Number(from.slice(0,2));
    // Do not silently truncate a primary event's range or shift its start.
    to=primaryEnd?(endDate===d&&endTime?endTime.slice(0,5):''):
      (hour<23?`${String(hour+1).padStart(2,'0')}:${from.slice(3,5)}`:'');
   }
  }
  const created=newLocationBlock(crypto.randomUUID(),copy?.location||(first?primaryVenue:{}),date,from,to);
  if(copy)created.capacity=copy.capacity;
  onChange([...blocks,created]);
 };
 const result=scheduleSlots(blocks);
 return <section className="event-location-editor" data-testid="event-location-editor">
  <header className="event-location-editor-heading"><div><h4>{greek?'Τοποθεσίες και ώρες ραντεβού':'Locations and appointment times'}</h4><p>{greek?'Προσθέστε όσες τοποθεσίες χρειάζονται. Κάθε τοποθεσία έχει δική της ημερομηνία και ωράριο. Δημιουργούνται αυτόματα διαθέσιμα ραντεβού ανά 60 λεπτά.':'Add multiple locations, each with its own date and time range. Available 60-minute appointments are created automatically.'}</p></div>
   <button type="button" data-testid="entry-add-location" className="btn secondary" disabled={blocks.length>=MAX_LOCATION_BLOCKS} onClick={()=>add()}><Plus size={16}/>{greek?'Προσθήκη τοποθεσίας':'Add location'}</button>
  </header>
  {!blocks.length&&<div className="event-location-empty">{greek?'Δεν έχετε προσθέσει τοποθεσίες. Χωρίς τοποθεσίες, η εγγραφή χρησιμοποιεί τα βασικά στοιχεία εκδήλωσης.':'No locations yet. Without locations, registration uses the primary event date and venue.'}</div>}
  {blocks.map((block,index)=>{
   const preview=scheduleSlots([block]);
   return <article className="event-location-block" key={block.id} data-testid={`event-location-${index}`}>
    <div className="event-location-block-head"><strong><MapPin size={17}/>{greek?'Τοποθεσία':'Location'} {index+1}</strong><div className="event-location-block-actions">
      <button type="button" className="btn secondary" disabled={blocks.length>=MAX_LOCATION_BLOCKS} data-testid={`entry-copy-location-${index}`} onClick={()=>add(block)}><Plus size={14}/>{greek?'Άλλη ημερομηνία εδώ':'Another date here'}</button>
      <button type="button" className="event-location-remove" data-testid={`entry-remove-location-${index}`} aria-label={greek?'Αφαίρεση τοποθεσίας':'Remove location'} onClick={()=>onChange(blocks.filter((_,i)=>i!==index))}><Trash2 size={17}/></button>
     </div></div>
    <div className="form-grid">
     <label>{greek?'Τοποθεσία · Αγγλικά':'Location · English'}<input data-testid={`entry-location-en-${index}`} value={block.location.en} onChange={e=>set(index,{location:{...block.location,en:e.target.value}})}/></label>
     <label>{greek?'Τοποθεσία · Ελληνικά':'Location · Greek'}<input data-testid={`entry-location-el-${index}`} value={block.location.el} onChange={e=>set(index,{location:{...block.location,el:e.target.value}})}/></label>
     <label>{greek?'Ημερομηνία':'Date'}<input data-testid={`entry-location-date-${index}`} type="date" value={block.date} onChange={e=>set(index,{date:e.target.value})}/></label>
     <label>{greek?'Ώρα έναρξης':'Start time'}<input data-testid={`entry-location-start-${index}`} type="time" step={60} value={block.from} onChange={e=>set(index,{from:e.target.value})}/></label>
     <label>{greek?'Ώρα λήξης':'End time'}<input data-testid={`entry-location-end-${index}`} type="time" step={60} value={block.to} onChange={e=>set(index,{to:e.target.value})}/></label>
     <label>{greek?'Θέσεις ανά ώρα · 0 = απεριόριστες':'Bookings per hour · 0 = unlimited'}<input type="number" min={0} max={100000} value={block.capacity} onChange={e=>set(index,{capacity:Number(e.target.value)})}/></label>
    </div>
    {preview.errors.length?<p className="event-location-hint">{greek?'Συμπληρώστε έγκυρα στοιχεία τοποθεσίας, ημερομηνίας και ωρών.':'Complete the location, date and time range to preview appointments.'}</p>:
    <div className="event-location-preview"><span><Clock3 size={15}/>{greek?'Διαθέσιμες ώρες':'Generated appointments'} ({preview.slots.length})</span><div>{preview.slots.map(slot=><span key={slot.id}>{block.from===block.to?'':new Intl.DateTimeFormat(greek?'el-CY':'en-GB',{timeZone:'Europe/Nicosia',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(slot.starts_at))}</span>)}</div></div>}
   </article>;
  })}
  {result.errors.length>0&&<p role="alert" className="event-location-error">{greek?'Ελέγξτε τις τοποθεσίες πριν αποθηκεύσετε: ':'Check locations before saving: '}{result.errors.join(' ')}</p>}
  {result.errors.length===0&&blocks.length>0&&<p className="event-location-summary">{greek?`Σύνολο: ${blocks.length} τοποθεσίες/ημερομηνίες, ${result.slots.length} ωριαία ραντεβού.`:`Total: ${blocks.length} location/date schedules, ${result.slots.length} one-hour appointments.`}</p>}
 </section>;
}
