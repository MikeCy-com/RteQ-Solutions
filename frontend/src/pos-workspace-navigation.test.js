import {posWorkspaceSections} from './pos-workspace-navigation';

test('cashier gets checkout first and can switch to terminals, receipts and shift history when permitted',()=>{
 expect(posWorkspaceSections({canSell:true,canManage:true,canRead:true,canReport:false})).toEqual({sections:['sale','terminals','receipts','history'],defaultId:'sale'});
});

test('POS manager without cashier rights opens terminal management first',()=>{
 expect(posWorkspaceSections({canSell:false,canManage:true,canRead:false,canReport:false})).toEqual({sections:['terminals','receipts'],defaultId:'terminals'});
});

test('accountant read-only view has terminal and receipt/history sections but no checkout controls',()=>{
 expect(posWorkspaceSections({canSell:false,canManage:false,canRead:true,canReport:true})).toEqual({sections:['terminals','receipts','history'],defaultId:'terminals'});
});

test('cashier with no read permission only sees checkout',()=>{
 expect(posWorkspaceSections({canSell:true,canManage:false,canRead:false,canReport:false})).toEqual({sections:['sale'],defaultId:'sale'});
});
