import {localDateTime,sessionDay} from './event-booking';
test('editor dates round trip without timezone drift',()=>{
 const value=new Date(2027,5,10,18,30).toISOString();
 expect(localDateTime(value)).toBe('2027-06-10T18:30');
 expect(new Date(localDateTime(value)).toISOString()).toBe(value);
});
test('session dates use venue time across UTC midnight',()=>{
 expect(sessionDay('2027-06-10T22:30:00Z')).toBe(sessionDay('2027-06-11T10:00:00Z'));
 expect(localDateTime('')).toBe('');
});
