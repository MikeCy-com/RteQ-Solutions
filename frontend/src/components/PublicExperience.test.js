import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PublicExperience from './PublicExperience';

jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('react-router-dom',()=>({useLocation:()=>({pathname:'/',search:''})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('the RTEQ network animation displays on sustained requests and only shows slow messaging after three seconds',async()=>{
 jest.useFakeTimers();
 const el=document.createElement('div'),root=createRoot(el);
 document.body.appendChild(el);
 await act(async()=>root.render(<PublicExperience/>));
 await act(async()=>document.dispatchEvent(new CustomEvent('rteq:network-activity',{detail:{id:1,state:'start'}})));
 await act(async()=>jest.advanceTimersByTime(649));
 expect(el.querySelector('[data-testid="rteq-signal-loading"]')).toBeNull();
 await act(async()=>jest.advanceTimersByTime(1));
 expect(el.querySelector('[data-testid="rteq-signal-loading"]')).not.toBeNull();
 expect(el.querySelector('[data-testid="rteq-signal-slow-notice"]')).toBeNull();
 await act(async()=>jest.advanceTimersByTime(2350));
 expect(el.querySelector('[data-testid="rteq-signal-slow-notice"]').textContent).toContain('Your connection is slow');
 await act(async()=>document.dispatchEvent(new CustomEvent('rteq:network-activity',{detail:{id:1,state:'end'}})));
 expect(el.querySelector('[data-testid="rteq-signal-loading"]')).toBeNull();
 await act(async()=>root.unmount());
 el.remove();jest.useRealTimers();
});

test('a quick public request never produces a slow connection notice',async()=>{
 jest.useFakeTimers();
 const el=document.createElement('div'),root=createRoot(el);
 document.body.appendChild(el);
 await act(async()=>root.render(<PublicExperience/>));
 await act(async()=>document.dispatchEvent(new CustomEvent('rteq:network-activity',{detail:{id:2,state:'start'}})));
 await act(async()=>jest.advanceTimersByTime(120));
 await act(async()=>document.dispatchEvent(new CustomEvent('rteq:network-activity',{detail:{id:2,state:'end'}})));
 await act(async()=>jest.advanceTimersByTime(3100));
 expect(el.querySelector('[data-testid="rteq-signal-loading"]')).toBeNull();
 await act(async()=>root.unmount());
 el.remove();jest.useRealTimers();
});
