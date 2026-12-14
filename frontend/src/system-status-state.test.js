import {statusLevel} from './system-status-state';
const now=Date.parse('2026-12-14T12:00:00Z');
const snapshot=(state='operational')=>({at:new Date(now).toISOString(),state,stale:false});
test('Verified healthy and unhealthy services retain their real state',()=>{
 expect(statusLevel(snapshot(),{now})).toBe('operational');
 expect(statusLevel(snapshot('unavailable'),{now})).toBe('unavailable');
 expect(statusLevel(snapshot('unavailable'),{now,slow:true})).toBe('unavailable');
});
test.each([undefined,{},{at:'invalid',state:'unavailable'}, {...snapshot('unavailable'),stale:true},
 {...snapshot(),at:new Date(now-151000).toISOString()}, {...snapshot(),at:new Date(now+1000).toISOString()}])('Unknown/stale samples cannot assert an outage or recovery',data=>{
 expect(statusLevel(data,{now})).toBe('warning');
});
test('A monitoring request failure is warning; explicit device offline remains distinct',()=>{
 expect(statusLevel(snapshot('unavailable'),{now,error:true})).toBe('warning');
 expect(statusLevel(undefined,{now,error:true,offline:true})).toBe('unavailable');
 expect(statusLevel(snapshot(),{now,slow:true})).toBe('warning');
});
