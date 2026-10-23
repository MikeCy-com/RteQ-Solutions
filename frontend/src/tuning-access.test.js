import {filterTuningOrders,isSupportOnlyTuningView} from './tuning-access';

describe('tuning role view boundaries',()=>{
 test('customer support receives the restricted order view unless a privileged tuning role is also assigned',()=>{
  expect(isSupportOnlyTuningView(['customer_support'])).toBe(true);
  expect(isSupportOnlyTuningView(['customer_support','finance_manager'])).toBe(true);
  expect(isSupportOnlyTuningView(['customer_support','tuning_manager'])).toBe(false);
  expect(isSupportOnlyTuningView(['technician'])).toBe(false);
 });

 test('order queue filter includes all rows or only the selected state',()=>{
  const rows=[{id:'a',status:'submitted',sla_overdue:true},{id:'b',status:'quality_review',sla_overdue:false},{id:'c',status:'fulfilled',sla_overdue:false}];
  expect(filterTuningOrders(rows,'all')).toEqual(rows);
  expect(filterTuningOrders(rows,'quality_review')).toEqual([rows[1]]);
  expect(filterTuningOrders(rows,'overdue')).toEqual([rows[0]]);
  const escalated=[{id:'d',status:'working',escalation_status:'open'},{id:'e',status:'working',escalation_status:'resolved'}];
  expect(filterTuningOrders(escalated,'escalated')).toEqual([escalated[0]]);
  const held=[{id:'f',status:'on_hold'},{id:'g',status:'working'}];
  expect(filterTuningOrders(held,'on_hold')).toEqual([held[0]]);
 });
});

