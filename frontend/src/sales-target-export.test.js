import {salesTargetExportFilename,salesTargetExportUrl} from './components/sales/salesTargetExport';

test('team target export includes only the selected month',()=>{
 expect(salesTargetExportUrl('2026-10')).toBe('/sales/targets.csv?month=2026-10');
 expect(salesTargetExportFilename('2026-10')).toBe('rteq-sales-targets-team-2026-10.csv');
});

test('individual target export preserves the selected owner scope',()=>{
 expect(salesTargetExportUrl('2026-10','rep/1')).toBe('/sales/targets.csv?month=2026-10&owner_user_id=rep%2F1');
 expect(salesTargetExportFilename('2026-10','rep/1')).toBe('rteq-sales-targets-salesperson-2026-10.csv');
});
