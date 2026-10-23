import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SupportTicketNotifications from './SupportTicketNotifications';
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

test('portal sees and can mark a public support reply notification read',async()=>{
 useApp.mockReturnValue({language:'en',user:{id:'portal-user'},error:jest.fn()});
 const notice={id:'notice-1',customer_id:'customer-1',kind:'support_ticket_reply',ticket_id:'ticket-1',ticket_no:'RT-123',subject:'ECU update',created_at:'2026-10-24T09:00:00+00:00',read_by:[]};
 api.mockImplementation((path)=>path==='/portal/notifications'?Promise.resolve([notice]):Promise.resolve({ok:true}));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportTicketNotifications/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="support-ticket-notification-notice-1"]')).not.toBeNull();
 expect(container.textContent).toContain('ECU update');
 await act(async()=>{container.querySelector('[data-testid="read-support-notification-notice-1"]').click();await Promise.resolve();await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/customers/customer-1/360/notifications/notice-1/read','POST');
 await act(async()=>root.unmount());
});
