import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import StaffEventBell from './StaffEventBell';

const mockNavigate=jest.fn();
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>({useNavigate:()=>mockNavigate}));
jest.mock('../context',()=>({useApp:()=>({language:'en',user:{id:'tech-1'}})}));
jest.mock('sonner',()=>({toast:{info:jest.fn(),error:jest.fn()}}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

afterEach(()=>{jest.resetAllMocks();document.body.innerHTML='';});

test('technician sees scoped work notifications and can mark all as read',async()=>{
 api.mockImplementation((path,method)=>{
  if(path==='/staff/event-notifications')return Promise.resolve({items:[
   {id:'ticket-event',kind:'support.ticket.assigned',entity_id:'ticket-1',
    summary:'New support assignment',created_at:'2026-11-24T09:00:00+00:00',unread:true,category:'support'},
  ],unread:1});
  if(path==='/staff/event-notifications/read-all'&&method==='POST')return Promise.resolve({ok:true,marked:1});
  return Promise.reject(new Error('Unexpected request '+path));
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>{root.render(<StaffEventBell/>);await Promise.resolve();});
 await act(async()=>node.querySelector('[data-testid="staff-notification-bell"]').click());
 expect(node.textContent).toContain('New support assignment');
 await act(async()=>{
  node.querySelector('[data-testid="staff-notifications-read-all"]').click();
  await Promise.resolve();
 });
 expect(api).toHaveBeenCalledWith('/staff/event-notifications/read-all','POST');
 expect(node.querySelector('[data-testid="staff-notifications-read-all"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});


test('revoked notification refuses navigation if read access has changed',async()=>{
 api.mockImplementation((path,method)=>{
  if(path==='/staff/event-notifications')return Promise.resolve({items:[
   {id:'event-revoked',kind:'support.ticket.assigned',entity_id:'ticket-1',
    summary:'Support assignment',created_at:'2026-11-24T09:00:00+00:00',unread:true},
  ]});
  if(path.includes('/read')&&method==='POST')return Promise.reject(new Error('Forbidden'));
  return Promise.reject(new Error('Unexpected request '+path));
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>{root.render(<StaffEventBell/>);await Promise.resolve();});
 await act(async()=>node.querySelector('[data-testid="staff-notification-bell"]').click());
 await act(async()=>{
  node.querySelector('[data-testid="staff-notification-event-revoked"]').click();
  await Promise.resolve();
 });
 expect(mockNavigate).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});
