/** Pure location/time selection helpers for published event registration slots. */
export type EventSlot={id:string;starts_at:string;ends_at?:string;location:{en?:string;el?:string};capacity?:number};
export const locationKey=(slot:EventSlot)=>slot.location?.en||slot.location?.el||slot.id;
export const eventLocations=(slots:EventSlot[])=>Array.from(new Set(slots.map(locationKey)));
export const slotsAtLocation=(slots:EventSlot[],key:string)=>slots.filter(s=>locationKey(s)===key).sort((a,b)=>a.starts_at.localeCompare(b.starts_at));
export const initialSlot=(slots:EventSlot[],requested:string)=>slots.find(s=>s.id===requested)||(slots.length===1?slots[0]:undefined);
