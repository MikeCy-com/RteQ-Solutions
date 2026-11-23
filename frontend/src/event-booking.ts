export type EventSession={id:string;starts_at:string;ends_at?:string;location:{en?:string;el?:string};capacity?:number};
export const EVENT_TIME_ZONE='Europe/Nicosia';
export const sessionLocationKey=(session:EventSession)=>JSON.stringify([session.location.en?.trim()||'',session.location.el?.trim()||'']);
export const sessionDay=(value:string)=>new Intl.DateTimeFormat('en-CA',{timeZone:EVENT_TIME_ZONE,year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(value));
// datetime-local uses the editor's browser timezone. Keep the displayed value
// and the Date constructor used on save in the same timezone.
export const localDateTime=(value:string)=>{
 const date=new Date(value);if(!value||!Number.isFinite(date.getTime()))return '';
 const pad=(n:number)=>String(n).padStart(2,'0');
 return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

// Store each generated hour as an ordinary event session: the API's existing
// validation, capacity limits, reminders and registration snapshots then apply.
export function hourlySessions(session:EventSession):EventSession[]{
 const start=new Date(session.starts_at),end=new Date(session.ends_at||'');
 if(!Number.isFinite(start.getTime())||!Number.isFinite(end.getTime())||end<=start)throw new Error('Set a valid start and end time first.');
 const cursor=new Date(start);if(cursor.getMinutes()||cursor.getSeconds()||cursor.getMilliseconds())cursor.setHours(cursor.getHours()+1,0,0,0);
 const slots:EventSession[]=[];
 while(cursor.getTime()+3600000<=end.getTime()){
  if(slots.length>=30)throw new Error('Use a shorter window: an event can have up to 30 appointment slots.');
  const starts_at=cursor.toISOString();cursor.setTime(cursor.getTime()+3600000);
  slots.push({...session,id:slots.length?(session.id==='session-primary'?`session-primary-hour-${slots.length}`:'session-'+crypto.randomUUID()):session.id,starts_at,ends_at:cursor.toISOString()});
 }
 if(!slots.length)throw new Error('The window must contain at least one full hour (for example, 18:00–19:00).');
 return slots;
}

/** The main Venue field is the first bookable location; editor sessions are
 * optional extra locations/times, not replacements for the main venue.
 * Expand a short start-end window automatically into real one-hour bookings.
 * Preserve IDs for already saved hourly sessions (and live reservations).
 */
export function prepareHourlyEventSessions(
 sessions:EventSession[],venue:{en?:string;el?:string},startsAt:string,endsAt:string
):EventSession[]{
 const primary={en:venue?.en?.trim()||'',el:venue?.el?.trim()||''};
 const normalized=(v?:{en?:string;el?:string})=>[(v?.en||'').trim().toLocaleLowerCase(),(v?.el||'').trim().toLocaleLowerCase()];
 let list=[...(sessions||[])];
 const key=normalized(primary);
 const matches=(v?:{en?:string;el?:string})=>{
  const target=normalized(v);
  return key.some((name,i)=>Boolean(name)&&name===target[i]);
 };
 if(key.some(Boolean)&&Boolean(startsAt)&&!list.some(s=>matches(s.location)||s.id.startsWith('session-primary'))){
  list=[{id:'session-primary',starts_at:startsAt,ends_at:endsAt,location:primary,capacity:0},...list];
 }
 list=list.map(s=>s.id.startsWith('session-primary')?{...s,location:primary}:s);
 const result:EventSession[]=[];
 for(const session of list){
  const start=Date.parse(session.starts_at),end=Date.parse(session.ends_at||'');
  if(Number.isFinite(start)&&Number.isFinite(end)&&end-start>3600000&&end-start<=30*3600000){
   result.push(...hourlySessions(session));
  }else result.push(session);
 }
 if(result.length>30)throw new Error('An event can have up to 30 hourly appointment slots. Reduce the time windows.');
 return result;
}
