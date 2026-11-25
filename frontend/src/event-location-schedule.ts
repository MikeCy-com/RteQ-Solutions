import {EventSession,EVENT_TIME_ZONE} from './event-booking';

export const MAX_EVENT_SLOTS=200;
export const MAX_LOCATION_BLOCKS=30;

export type LocationBlock={
 id:string;
 location:{en:string;el:string};
 date:string;
 from:string;
 to:string;
 capacity:number;
 source_slots:EventSession[];
};

const parts=(date:Date)=>{
 const fields=new Intl.DateTimeFormat('en-GB',{timeZone:EVENT_TIME_ZONE,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(date);
 const get=(type:string)=>fields.find(part=>part.type===type)?.value||'';
 return {day:`${get('year')}-${get('month')}-${get('day')}`,time:`${get('hour')}:${get('minute')}`};
};

const instant=(date:string,time:string)=>{
 if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!/^\d{2}:\d{2}$/.test(time))throw new Error('Complete the date and times.');
 const [year,month,day]=date.split('-').map(Number);
 const [hour,minute]=time.split(':').map(Number);
 if(month<1||month>12||day<1||day>31||hour>23||minute>59)throw new Error('Enter a valid date and time.');
 const base=Date.UTC(year,month-1,day,hour,minute);
 const valid=[120,180].map(offset=>new Date(base-offset*60000)).filter(candidate=>{
  const found=parts(candidate);
  return found.day===date&&found.time===time;
 });
 if(valid.length!==1)throw new Error('Choose a non-ambiguous local time (Europe/Nicosia daylight-saving change).');
 return valid[0];
};

export function nicosiaLocalDateTime(value:string){
 if(!value)return '';
 const parsed=new Date(value);
 if(!Number.isFinite(parsed.getTime()))return '';
 const local=parts(parsed);
 return `${local.day}T${local.time}`;
}

export function nicosiaLocalToUtc(value:string){
 const [date,time]=value.split('T');
 return instant(date||'',time||'');
}

const hourLength=(slot:EventSession)=>slot.ends_at&&Date.parse(slot.ends_at)-Date.parse(slot.starts_at)===3600000;
const equalVenue=(a:LocationBlock['location'],b:LocationBlock['location'])=>a.en.trim()===b.en?.trim()&&a.el.trim()===b.el?.trim();

export function scheduleBlocksFromSessions(sessions:EventSession[],makeId:()=>string):LocationBlock[]{
 const blocks:LocationBlock[]=[];
 const sorted=[...sessions].filter(s=>Number.isFinite(Date.parse(s.starts_at))).sort((a,b)=>Date.parse(a.starts_at)-Date.parse(b.starts_at));
 for(const slot of sorted){
  const start=parts(new Date(slot.starts_at));
  const end=slot.ends_at&&Number.isFinite(Date.parse(slot.ends_at))?parts(new Date(slot.ends_at)):parts(new Date(Date.parse(slot.starts_at)+3600000));
  const venue={en:slot.location?.en||'',el:slot.location?.el||''};
  // Another venue may have a session between adjacent hours of this venue.
  // Search compatible groups instead of assuming global chronological adjacency.
  const previous=blocks.find(candidate=>{
   const earlier=candidate.source_slots[candidate.source_slots.length-1];
   return Boolean(earlier&&hourLength(earlier)&&hourLength(slot)&&candidate.date===start.day&&
    equalVenue(candidate.location,venue)&&candidate.capacity===(slot.capacity||0)&&
    Date.parse(earlier.ends_at!)===Date.parse(slot.starts_at));
  });
  if(previous){
   previous.to=end.time;
   previous.source_slots.push(slot);
  }else{
   blocks.push({id:makeId(),location:venue,date:start.day,from:start.time,to:end.time,capacity:slot.capacity||0,source_slots:[slot]});
  }
 }
 return blocks;
}

export function newLocationBlock(id:string,venue:{en?:string;el?:string}={},date='',from='09:00',to='10:00'):LocationBlock{
 return {id,location:{en:venue.en||'',el:venue.el||''},date,from,to,capacity:1,source_slots:[]};
}

export function scheduleSlots(blocks:LocationBlock[]):{slots:EventSession[];errors:string[]}{
 const slots:EventSession[]=[];
 const errors:string[]=[];
 const occupied=new Set<string>();
 const windows=new Map<string,Array<{from:number;to:number}>>();
 if(blocks.length>MAX_LOCATION_BLOCKS)errors.push(`Maximum ${MAX_LOCATION_BLOCKS} location schedules per event.`);
 blocks.forEach((block,index)=>{
  const label=`Location ${index+1}`;
  if(!block.location.en.trim()||!block.location.el.trim()){errors.push(`${label}: provide location in English and Greek.`);return;}
  try{
   const start=instant(block.date,block.from);
   const end=instant(block.date,block.to);
   const minutes=(end.getTime()-start.getTime())/60000;
   if(minutes<60||minutes%60!==0)throw new Error('The end must be after the start in complete 60-minute intervals.');
   if(!Number.isInteger(block.capacity)||block.capacity<0||block.capacity>100000)throw new Error('Enter a valid capacity per appointment.');
   const count=minutes/60;
   if(slots.length+count>MAX_EVENT_SLOTS)throw new Error(`Maximum ${MAX_EVENT_SLOTS} one-hour appointments per event.`);
   for(let i=0;i<count;i++){
    const begins=new Date(start.getTime()+i*3600000);
    const finishes=new Date(begins.getTime()+3600000);
    // Never create an appointment spilling past this location's selected date/window.
    if(finishes.getTime()>end.getTime())throw new Error('An appointment exceeds the location time range.');
    const venueKey=[block.location.en.trim().toLocaleLowerCase(),block.location.el.trim().toLocaleLowerCase()].join('|');
    const locationKey=venueKey+'|'+begins.toISOString();
    const previousWindows=windows.get(venueKey)||[];
    if(occupied.has(locationKey)||previousWindows.some(w=>begins.getTime()<w.to&&finishes.getTime()>w.from))
     throw new Error('The same location has duplicate or overlapping appointment times.');
    occupied.add(locationKey);
    previousWindows.push({from:begins.getTime(),to:finishes.getTime()});
    windows.set(venueKey,previousWindows);
    const previous=block.source_slots.find(s=>Date.parse(s.starts_at)===begins.getTime());
    slots.push({id:previous?.id||`slot-${block.id}-${i}`,starts_at:begins.toISOString(),ends_at:finishes.toISOString(),location:{...block.location},capacity:block.capacity});
   }
  }catch(err){errors.push(`${label}: ${(err as Error).message}`);}
 });
 return {slots,errors};
}
