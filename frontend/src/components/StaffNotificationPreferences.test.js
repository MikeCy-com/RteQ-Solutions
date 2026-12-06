import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import StaffNotificationPreferences from './StaffNotificationPreferences';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({user:{id:'tech-1'},language:'en',error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

afterEach(()=>{jest.resetAllMocks();document.body.innerHTML='';});

test('technicians see only authorized categories and critical notifications are mandatory',async()=>{
 api.mockImplementation((path,method,body)=>{
  if(path==='/staff/event-notifications/preferences'&&method===undefined)
   return Promise.resolve({categories:{support:true,tuning:true,remote:true},
    available_categories:['support','tuning','remote'],mandatory_categories:['critical'],in_app_enabled:true});
  if(path==='/staff/event-notifications/preferences'&&method==='PATCH')
   return Promise.resolve({categories:{support:false,tuning:true,remote:true},
    available_categories:['support','tuning','remote'],mandatory_categories:['critical']});
  return Promise.reject(new Error('Unexpected '+path));
 });
 const mockChanged=jest.fn().mockResolvedValue(undefined);
 const node=document.createElement('div'),root=createRoot(node);
 const profile={notification_preferences:{in_app:true,email:false},email_verified:true,email_delivery_available:false};
 await act(async()=>{root.render(<StaffNotificationPreferences profile={profile} onChanged={mockChanged}/>);await Promise.resolve();});
 expect(node.querySelector('[data-testid="staff-notification-pref-support"]')).not.toBeNull();
 expect(node.querySelector('[data-testid="staff-notification-pref-finance"]')).toBeNull();
 expect(node.textContent).toContain('cannot be disabled');
 await act(async()=>{
  node.querySelector('[data-testid="staff-notification-pref-support"]').click();
  await Promise.resolve();
 });
 expect(api).toHaveBeenCalledWith('/staff/event-notifications/preferences','PATCH',{categories:{support:false}});
 await act(async()=>root.unmount());
});

test('email opt-in uses existing personal notification preference route',async()=>{
 api.mockImplementation((path,method,body)=>{
  if(path==='/staff/event-notifications/preferences'&&method===undefined)
   return Promise.resolve({categories:{support:true},available_categories:['support'],
    mandatory_categories:['critical'],in_app_enabled:true});
  if(path==='/auth/profile/notifications'&&method==='PATCH')
   return Promise.resolve({notification_preferences:{email:true}});
  return Promise.reject(new Error('Unexpected '+path));
 });
 const onChanged=jest.fn().mockResolvedValue(undefined);
 const node=document.createElement('div'),root=createRoot(node);
 const profile={notification_preferences:{in_app:true,email:false},email_verified:true,email_delivery_available:true};
 await act(async()=>{root.render(<StaffNotificationPreferences profile={profile} onChanged={onChanged}/>);await Promise.resolve();});
 await act(async()=>{
  node.querySelector('[data-testid="staff-notification-email"]').click();
  await Promise.resolve();await Promise.resolve();
 });
 expect(api).toHaveBeenCalledWith('/auth/profile/notifications','PATCH',{email:true});
 expect(onChanged).toHaveBeenCalled();
 await act(async()=>root.unmount());
});
