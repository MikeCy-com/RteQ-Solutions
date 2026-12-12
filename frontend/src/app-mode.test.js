import {accountHome,portalHome} from './app-mode';

test.each(['super_admin','admin','manager','finance','finance_manager','accountant_read_only','marketing','technician','custom_workshop_manager'])('%s starts inside the staff workspace',role=>{
 expect(accountHome({roles:[role]})).toBe('/workspace');
});
test('mixed roles and portal switching keep distinct account homes',()=>{
 const mixed={roles:['dealer','technician']};
 expect(accountHome(mixed)).toBe('/workspace');
 expect(portalHome(mixed)).toBe('/portal');
});
test.each(['customer','dealer'])('%s keeps personal and pending business limits',role=>{
 const user={roles:[role]};
 expect(accountHome(user)).toBe('/portal');
 expect(accountHome({...user,account_type:'individual'})).toBe('/portal/shop/orders');
 expect(accountHome({...user,account_type:'business'})).toBe('/portal/business/pending');
 expect(accountHome({...user,account_type:'business',business_approval_state:'approved'})).toBe('/portal');
});
test('a guest must log in',()=>expect(accountHome(null)).toBe('/login'));
