import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import UserPermissionOverrides from './UserPermissionOverrides';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('./InlineError',()=>({InlineError:()=>null}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Empty:({title})=>ReactLib.createElement('div',null,title),
  Field:({label,children,hint})=>ReactLib.createElement('label',null,label,children,hint),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,
   ReactLib.createElement('button',{type:'button',onClick:onClose},'Cancel'),
   ReactLib.createElement('button',{type:'submit',disabled:busy,'data-testid':'form-submit'},'Save')),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
  SearchInput:({value,onChange,placeholder})=>ReactLib.createElement('input',{type:'search',value,onChange:event=>onChange(event.target.value),placeholder}),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('loads the permission catalog and saves direct grants and denials with an audit reason',async()=>{
 api.mockResolvedValueOnce({user_id:'staff-1',roles:['technician'],security_version:7,grants:[],denials:[],permission_catalog:[
  {permission:'file.read',roles:['technician'],can_override:true,legacy:false},
  {permission:'finance.read',roles:['finance','super_admin'],can_override:true,legacy:false},
 ]}).mockResolvedValueOnce({ok:true});
 const onClose=jest.fn(),onSaved=jest.fn(),container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<UserPermissionOverrides target={{id:'staff-1',name:'Technician',roles:['technician']}} onClose={onClose} onSaved={onSaved}/>);await Promise.resolve();});
 expect(api).toHaveBeenNthCalledWith(1,'/admin/users/staff-1/permission-overrides');
 expect(container.querySelector('[data-testid="permission-override-file.read"]')).not.toBeNull();
 const financeMode=container.querySelector('[data-testid="permission-mode-finance.read"]');
 await act(async()=>{
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(financeMode,'grant');
  financeMode.dispatchEvent(new Event('change',{bubbles:true}));
 });
 const reason=container.querySelector('[data-testid="permission-change-reason"]');
 await act(async()=>{
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(reason,'Temporary finance cover');
  reason.dispatchEvent(new Event('input',{bubbles:true}));
  reason.dispatchEvent(new Event('change',{bubbles:true}));
 });
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api).toHaveBeenNthCalledWith(2,'/admin/users/staff-1/permission-overrides','PUT',{
  security_version:7,grants:['finance.read'],denials:[],reason:'Temporary finance cover',
 });
 expect(onSaved).toHaveBeenCalledTimes(1);
 expect(onClose).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());
});
