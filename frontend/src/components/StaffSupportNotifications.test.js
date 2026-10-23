import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import StaffSupportNotifications from './StaffSupportNotifications';
import {api} from '../api';
import {useApp} from '../context';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=>require('react').createElement('a',{href:to,...props},children)}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,...props})=>ReactLib.createElement('button',props,children),DateText:({value})=>ReactLib.createElement('time',null,value)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('staff can open and mark an assigned ticket reply notification read',async()=>{
 useApp.mockReturnValue({language:'en',error:jest.fn()});
 const notice={id:'notice-1',customer_id:'customer-1',ticket_id:'ticket-1',ticket_no:'RT-123',kind:'support_customer_reply',customer_name:'Customer Ltd',created_at:'2026-10-24T09:00:00+00:00'};
 api.mockImplementation((path)=>path==='/staff/support-notifications'?Promise.resolve([notice]):Promise.resolve({ok:true}));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<StaffSupportNotifications/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="staff-support-notification-notice-1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="open-staff-support-notice-1"]').getAttribute('href')).toBe('/workspace/support/ticket-1');
 await act(async()=>{container.querySelector('[data-testid="read-staff-support-notice-1"]').click();await Promise.resolve();await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/staff/support-notifications/notice-1/read','POST');
 await act(async()=>root.unmount());
});
