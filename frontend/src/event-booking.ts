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
