import {reportExportFilename,reportQueryString,reportRangeValid} from './pages/reporting';

test('date filter query omits empty bounds and preserves selected days',()=>{
 expect(reportQueryString()).toBe('');
 expect(reportQueryString('2026-10-01','2026-10-31')).toBe('from=2026-10-01&to=2026-10-31');
 expect(reportQueryString('2026-10-01','')).toBe('from=2026-10-01');
 expect(reportQueryString('2026-10-01','2026-10-31','customer/1')).toBe('from=2026-10-01&to=2026-10-31&customer_id=customer%2F1');
});

test('report date ranges reject reversed bounds',()=>{
 expect(reportRangeValid('2026-10-01','2026-10-31')).toBe(true);
 expect(reportRangeValid('2026-10-31','2026-10-01')).toBe(false);
 expect(reportRangeValid('','2026-10-01')).toBe(true);
});

test('customer export names include active date bounds',()=>{
 expect(reportExportFilename()).toBe('rteq-customers.csv');
 expect(reportExportFilename('2026-10-01','2026-10-31')).toBe('rteq-customers_2026-10-01_to_2026-10-31.csv');
});
