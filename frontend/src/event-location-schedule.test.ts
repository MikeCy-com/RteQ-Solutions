import {newLocationBlock,scheduleSlots,scheduleBlocksFromSessions,MAX_EVENT_SLOTS} from './event-location-schedule';

const block=(id:string,date:string,from:string,to:string,en:string,el:string)=>{
 const result=newLocationBlock(id,{en,el},date,from,to);
 result.capacity=1;
 return result;
};

describe('multi-location event appointment schedules',()=>{
 test('builds a full set of hourly appointments for two different locations and dates',()=>{
  const result=scheduleSlots([
   block('crete','2027-02-10','10:00','13:00','Crete','Κρήτη'),
   block('nicosia','2027-02-12','15:00','17:00','Nicosia','Λευκωσία')
  ]);
  expect(result.errors).toEqual([]);
  expect(result.slots).toHaveLength(5);
  expect(result.slots.map(s=>s.location.en)).toEqual(['Crete','Crete','Crete','Nicosia','Nicosia']);
  expect(result.slots.every(s=>Date.parse(s.ends_at!)-Date.parse(s.starts_at)===3600000)).toBe(true);
  expect(result.slots[0].starts_at).toBe('2027-02-10T08:00:00.000Z');
 });
 test('handles Cyprus summer time and rejects non-existent DST hour',()=>{
  const summer=scheduleSlots([block('l','2027-07-12','10:00','12:00','Limassol','Λεμεσός')]);
  expect(summer.errors).toEqual([]);
  expect(summer.slots[0].starts_at).toBe('2027-07-12T07:00:00.000Z');
  const skipped=scheduleSlots([block('l','2027-03-28','03:00','04:00','Limassol','Λεμεσός')]);
  expect(skipped.errors).not.toHaveLength(0);
 });
 test('does not allow incomplete windows, overlapping slots, or more than the event cap',()=>{
  expect(scheduleSlots([block('a','2027-02-10','10:00','11:30','Crete','Κρήτη')]).errors).not.toHaveLength(0);
  expect(scheduleSlots([block('a','2027-02-10','11:00','10:00','Crete','Κρήτη')]).errors).not.toHaveLength(0);
  expect(scheduleSlots([block('a','2027-02-10','10:00','12:00','Crete','Κρήτη'),block('b','2027-02-10','11:00','13:00','Crete','Κρήτη')]).errors).not.toHaveLength(0);
  expect(scheduleSlots([block('a','2027-02-10','10:00','12:00','Crete','Κρήτη'),block('b','2027-02-10','10:30','12:30','Crete','Κρήτη')]).errors).not.toHaveLength(0);
  expect(scheduleSlots([block('a','2027-02-10','10:00','12:00','Crete','Κρήτη'),block('b','2027-02-10','10:30','12:30','Nicosia','Λευκωσία')]).errors).toHaveLength(0);
  expect(MAX_EVENT_SLOTS).toBe(200);
 });
 test('preserves prior slot ids and collapses adjacent hourly slots for later editing',()=>{
  const original=scheduleSlots([block('original','2027-02-10','09:00','12:00','Crete','Κρήτη')]).slots;
  const grouped=scheduleBlocksFromSessions(original,()=> 'reloaded');
  expect(grouped).toHaveLength(1);
  expect(grouped[0].from).toBe('09:00');
  expect(grouped[0].to).toBe('12:00');
  const regenerated=scheduleSlots(grouped);
  expect(regenerated.errors).toEqual([]);
  expect(regenerated.slots.map(s=>s.id)).toEqual(original.map(s=>s.id));
 });
 test('keeps existing single manual sessions editable',()=>{
  const old=[{id:'legacy',starts_at:'2027-02-10T09:00:00+02:00',location:{en:'Crete',el:'Κρήτη'},capacity:0}];
  const grouped=scheduleBlocksFromSessions(old,()=> 'legacy-block');
  expect(grouped).toHaveLength(1);
  expect(grouped[0].capacity).toBe(0);
  expect(scheduleSlots(grouped).slots[0].id).toBe('legacy');
 });
});
