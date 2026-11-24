import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import WinolsActionAlerts from './WinolsActionAlerts';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return{Link:({to,children,...props})=>ReactLib.createElement('a',{href:to,...props},children)};
});
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return{Button:({children,...props})=>ReactLib.createElement('button',props,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const alert={id:'job-123',order_id:'order-123',order_no:'FS-123',
 status:'no_match',action_status:'open',action_title:'No matching project',
 next_action:'Review the original'};

test('no-match makes a prominent staff-only action alert and routes to order',async()=>{
 api.mockResolvedValue([alert]);
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{root.render(<WinolsActionAlerts language="en"
  onError={jest.fn()}/>);await new Promise(resolve=>setTimeout(resolve,0));});
 expect(container.textContent).toContain('Technician or admin action required');
 expect(container.textContent).toContain('No matching file found');
 expect(container.querySelector('a').getAttribute('href')).toBe('/workspace/files/order-123');
 const submit=Array.from(container.querySelectorAll('button')).find(b=>b.textContent.includes('Acknowledge'));
 expect(submit.disabled).toBe(true);
 await act(async()=>{
  const text=container.querySelector('textarea');
  text.value='Manually review original ECU firmware.';
  text.dispatchEvent(new Event('input',{bubbles:true}));
  text.dispatchEvent(new Event('change',{bubbles:true}));
 });
 await act(async()=>root.unmount());container.remove();
 api.mockReset();
});

test('staff sees a visible warning when the alert feed cannot be checked',async()=>{
 api.mockRejectedValue(new Error('Network unavailable'));
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{
  root.render(<WinolsActionAlerts language="en" onError={jest.fn()}/>);
  await new Promise(resolve=>setTimeout(resolve,0));
 });
 expect(container.querySelector('[data-testid="winols-alerts-unavailable"]')).not.toBeNull();
 expect(container.textContent).toContain('Alert status is unverified');
 await act(async()=>root.unmount());container.remove();
 api.mockReset();
});
