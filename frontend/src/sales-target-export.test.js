import {salesTargetExportFilename,salesTargetExportUrl} from './components/sales/salesTargetExport';
import {salesTargetHistoryUrl} from './components/sales/salesTargetHistory';

test('team target export includes only the selected month',()=>{
 expect(salesTargetExportUrl('2026-10')).toBe('/sales/targets.csv?month=2026-10');
 expect(salesTargetExportFilename('2026-10')).toBe('rteq-sales-targets-team-2026-10.csv');
});

test('sales target order history uses selected month, owner and page',()=>{
 const url=salesTargetHistoryUrl('2026-10','rep/1',3,25);
 expect(url).toBe('/sales/targets/orders?month=2026-10&page=3&page_size=25&owner_user_id=rep%2F1');
});

test('sales target team order history omits an empty owner filter',()=>{
 expect(salesTargetHistoryUrl('2026-10')).toBe('/sales/targets/orders?month=2026-10&page=1&page_size=20');
});

test('individual target export preserves the selected owner scope',()=>{
 expect(salesTargetExportUrl('2026-10','rep/1')).toBe('/sales/targets.csv?month=2026-10&owner_user_id=rep%2F1');
 expect(salesTargetExportFilename('2026-10','rep/1')).toBe('rteq-sales-targets-salesperson-2026-10.csv');
});
