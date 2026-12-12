import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import RoleCapabilityMatrix from './RoleCapabilityMatrix';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Empty:({title})=>ReactLib.createElement('div',null,title),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy,'data-testid':'save-role-capabilities'},'save')),
  Modal:({open,children})=>open?ReactLib.createElement('div',{'data-testid':'role-capability-modal'},children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});
jest.mock('./InlineError',()=>({InlineError:()=>null}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('shows server-defined role capabilities and filters without issuing mutations',async()=>{
 api.mockResolvedValue({roles:[
  {role:'admin',permissions:['customer.read','file.read']},
  {role:'technician',permissions:['file.read','tuning.files.work']},
 ]});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<RoleCapabilityMatrix/>);await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/admin/role-capabilities');
 expect(container.querySelector('[data-testid="role-capability-admin"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="role-capability-technician"]')).not.toBeNull();
 expect(container.querySelectorAll('.role-capability-tag')).toHaveLength(4);
 await act(async()=>{
  const filter=container.querySelector('[data-testid="role-capability-filter"]');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(filter,'tuning.files.work');
  filter.dispatchEvent(new Event('input',{bubbles:true}));
  filter.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(container.querySelector('[data-testid="role-capability-admin"]')).toBeNull();
 expect(container.querySelector('[data-testid="role-capability-technician"]')).not.toBeNull();
 expect(api).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());
});

test('edits an unlocked role bundle with a reason while leaving protected roles locked',async()=>{
 const initial={roles:[
  {role:'technician',permissions:['support.read'],default_permissions:['file.read','support.read'],allowed_permissions:['file.read','support.read'],record_version:4,editable:true},
  {role:'super_admin',permissions:['support.read','file.read'],default_permissions:['support.read','file.read'],record_version:0,editable:false},
 ]};
 api.mockImplementation((path,method)=>path==='/admin/role-capabilities'&&method===undefined?Promise.resolve(initial):Promise.resolve({ok:true}));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<RoleCapabilityMatrix/>);await Promise.resolve();});
 expect(container.querySelector('[data-testid="role-capability-edit-super_admin"]')).toBeNull();
 await act(async()=>{container.querySelector('[data-testid="role-capability-edit-technician"]').click();});
 const permission=container.querySelector('[data-testid="role-permission-file.read"]');
 await act(async()=>permission.click());
 const reason=container.querySelector('[data-testid="role-capability-reason"]');
 await act(async()=>{
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(reason,'Align workshop support access');
  reason.dispatchEvent(new Event('input',{bubbles:true}));
  reason.dispatchEvent(new Event('change',{bubbles:true}));
 });
 await act(async()=>{container.querySelector('[data-testid="role-capability-editor"]').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/admin/role-capabilities/technician','PUT',{
  record_version:4,permissions:['file.read','support.read'],reason:'Align workshop support access',
 });
 await act(async()=>root.unmount());
});

test('a template starts with the currently allowed permissions and stays editable',async()=>{
 api.mockResolvedValue({roles:[{role:'marketing',editable:true,permissions:['marketing.write']},{role:'admin',editable:false,permissions:['users.write']}]});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>root.render(<RoleCapabilityMatrix/>));
 expect(container.querySelector('[data-testid="role-template-admin"]')).toBeNull();
 await act(async()=>container.querySelector('[data-testid="role-template-marketing"]').click());
 expect(container.querySelector('[data-testid="custom-role-key"]').value).toBe('custom_marketing');
 const check=container.querySelector('[data-testid="role-permission-marketing.write"]');
 expect(check.checked).toBe(true);
 await act(async()=>check.click());
 expect(check.checked).toBe(false);
 await act(async()=>root.unmount());
});
