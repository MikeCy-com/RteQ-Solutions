import {filterTuningOrders,isSupportOnlyTuningView} from './tuning-access';

describe('tuning role view boundaries',()=>{
 test('customer support receives the restricted order view unless a privileged tuning role is also assigned',()=>{
  expect(isSupportOnlyTuningView(['customer_support'])).toBe(true);
  expect(isSupportOnlyTuningView(['customer_support','finance_manager'])).toBe(true);
  expect(isSupportOnlyTuningView(['customer_support','tuning_manager'])).toBe(false);
  expect(isSupportOnlyTuningView(['technician'])).toBe(false);
 });

 test('order queue filter includes all rows or only the selected state',()=>{
  const rows=[{id:'a',status:'submitted'},{id:'b',status:'quality_review'},{id:'c',status:'fulfilled'}];
  expect(filterTuningOrders(rows,'all')).toEqual(rows);
  expect(filterTuningOrders(rows,'quality_review')).toEqual([rows[1]]);
 });
});
