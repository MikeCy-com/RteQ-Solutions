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
  Empty:({title})=>ReactLib.createElement('div',null,title),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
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
