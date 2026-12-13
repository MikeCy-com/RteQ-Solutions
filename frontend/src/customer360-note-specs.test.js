import {recordSpecs} from './components/customer360/RecordForm';

jest.mock('./components/Elements',()=>({Modal:()=>null,Field:()=>null,Button:()=>null,FormActions:()=>null}));

test('private note editor exposes the specified optional workflow fields',()=>{
 const specs=recordSpecs('notes');
 expect(specs.map(spec=>spec.key)).toEqual(['text','category','priority','pinned','attachment_id','reminder_at','mention_user_id']);
 expect(specs.find(spec=>spec.key==='attachment_id')?.type).toBe('document');
 expect(specs.find(spec=>spec.key==='reminder_at')?.type).toBe('datetime-local');
 expect(specs.find(spec=>spec.key==='mention_user_id')?.type).toBe('note-staff');
});

test('new contact editor defaults to customer read only',()=>{
 const specs=recordSpecs('contacts');
 expect(specs.find(spec=>spec.key==='portal_enabled')?.value).toBe(false);
 expect(specs.find(spec=>spec.key==='portal_permissions')?.value).toEqual(['customer.read']);
 expect(specs.find(spec=>spec.key==='portal_permissions')?.options).toContain('customer.activity.read');
});
