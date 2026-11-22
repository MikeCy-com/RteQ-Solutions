import {eventLocations,slotsAtLocation,initialSlot} from './event-registration-choices';

const slots=[
 {id:'lim-10',starts_at:'2027-02-10T10:00:00+02:00',location:{en:'Limassol',el:'Λεμεσός'}},
 {id:'nic-11',starts_at:'2027-02-11T11:00:00+02:00',location:{en:'Nicosia',el:'Λευκωσία'}},
 {id:'lim-14',starts_at:'2027-02-10T14:00:00+02:00',location:{en:'Limassol',el:'Λεμεσός'}},
];

test('each location lists its own chronological appointment times',()=>{
 expect(eventLocations(slots)).toEqual(['Limassol','Nicosia']);
 expect(slotsAtLocation(slots,'Limassol').map(s=>s.id)).toEqual(['lim-10','lim-14']);
 expect(slotsAtLocation(slots,'Nicosia').map(s=>s.id)).toEqual(['nic-11']);
});
test('deep link preselects only a published session id',()=>{
 expect(initialSlot(slots,'nic-11')?.id).toBe('nic-11');
 expect(initialSlot(slots,'invalid')).toBeUndefined();
 expect(initialSlot([slots[0]],'invalid')?.id).toBe('lim-10');
});
