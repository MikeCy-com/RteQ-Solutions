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
  slots.push({...session,id:slots.length?'session-'+crypto.randomUUID():session.id,starts_at,ends_at:cursor.toISOString()});
 }
 if(!slots.length)throw new Error('The window must contain at least one full hour (for example, 18:00–19:00).');
 return slots;
}
