import {fileOrderStatusLabel} from './file-order-notifications';

test('file order notification statuses are localized and unknown states remain visible',()=>{
 expect(fileOrderStatusLabel('quality_review','en')).toBe('Quality review');
 expect(fileOrderStatusLabel('quality_review','el')).toBe('Έλεγχος ποιότητας');
 expect(fileOrderStatusLabel('future_status','en')).toBe('future_status');
});
