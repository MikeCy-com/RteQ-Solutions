import {canManuallyRetryEmailJob} from './email-outbox-state';

describe('email outbox retry visibility',()=>{
 const eligible={kind:'notification',state:'dead',retryable:true};

 test('shows retry only for a permitted dead customer notice with SMTP configured',()=>{
  expect(canManuallyRetryEmailJob(eligible,true)).toBe(true);
 });

 test('hides retry while SMTP is unavailable or the notice is not server-approved',()=>{
  expect(canManuallyRetryEmailJob(eligible,false)).toBe(false);
  expect(canManuallyRetryEmailJob({...eligible,retryable:false},true)).toBe(false);
 });

 test('never replays account verification or password-reset links',()=>{
  expect(canManuallyRetryEmailJob({...eligible,kind:'verify'},true)).toBe(false);
  expect(canManuallyRetryEmailJob({...eligible,kind:'reset'},true)).toBe(false);
 });

 test('does not show retry for a queued, active, or completed notification',()=>{
  for(const state of ['pending','retry','sending','sent','expired','cancelled']){
   expect(canManuallyRetryEmailJob({...eligible,state},true)).toBe(false);
  }
 });
});
