import {localDateTime,sessionDay,hourlySessions,prepareHourlyEventSessions} from './event-booking';
test('editor dates round trip without timezone drift',()=>{
 const value=new Date(2027,5,10,18,30).toISOString();
 expect(localDateTime(value)).toBe('2027-06-10T18:30');
 expect(new Date(localDateTime(value)).toISOString()).toBe(value);
});
test('creates hourly appointments inside the event window with separate capacities',()=>{
 Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn().mockReturnValueOnce('b').mockReturnValueOnce('c').mockReturnValueOnce('d')}});
 const session={id:'venue-a',starts_at:new Date(2027,5,10,18,0).toISOString(),ends_at:new Date(2027,5,10,22,0).toISOString(),location:{en:'Venue A'},capacity:1};
 const slots=hourlySessions(session);
 expect(slots.map(s=>new Date(s.starts_at).getHours())).toEqual([18,19,20,21]);
 expect(slots.every(s=>Date.parse(s.ends_at)-Date.parse(s.starts_at)===3600000&&s.capacity===1)).toBe(true);
 expect(new Set(slots.map(s=>s.id)).size).toBe(4);
 expect(slots[0].id).toBe('venue-a');
 expect(session.ends_at).toBe(new Date(2027,5,10,22,0).toISOString());
});
test('offers whole clock hours only, never past the end of the event',()=>{
 const slots=hourlySessions({id:'a',starts_at:new Date(2027,5,10,18,30).toISOString(),ends_at:new Date(2027,5,10,20,30).toISOString(),location:{en:'Venue'}});
 expect(slots.map(s=>new Date(s.starts_at).getHours())).toEqual([19]);
 expect(()=>hourlySessions({id:'a',starts_at:'invalid',location:{en:'Venue'}})).toThrow('start and end');
});
test('session dates use venue time across UTC midnight',()=>{
 expect(sessionDay('2027-06-10T22:30:00Z')).toBe(sessionDay('2027-06-11T10:00:00Z'));
 expect(localDateTime('')).toBe('');
});

test('event venue is always first and each location is offered by hour',()=>{
 Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn().mockReturnValueOnce('second-1').mockReturnValueOnce('second-2')}});
 const start=new Date(2027,5,10,18).toISOString(),end=new Date(2027,5,10,21).toISOString();
 const second={id:'second',starts_at:start,ends_at:end,location:{en:'Nicosia',el:'Λευκωσία'},capacity:1};
 const slots=prepareHourlyEventSessions([second],{en:'Limassol',el:'Λεμεσός'},start,end);
 expect(slots).toHaveLength(6);
 expect(slots.map(s=>s.location.en)).toEqual(['Limassol','Limassol','Limassol','Nicosia','Nicosia','Nicosia']);
 expect(slots.map(s=>new Date(s.starts_at).getHours())).toEqual([18,19,20,18,19,20]);
 expect(slots.filter(s=>s.location.en==='Nicosia').every(s=>s.capacity===1)).toBe(true);
 expect(slots[0].id).toBe('session-primary');
 const again=prepareHourlyEventSessions(slots,{en:'Limassol',el:'Λεμεσός'},start,end);
 expect(again).toEqual(slots);
});
test('empty event draft does not invent a session without a start time',()=>{
 expect(prepareHourlyEventSessions([],{en:'Nicosia'},'','')).toEqual([]);
});
