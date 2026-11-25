import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FileCustomerProgress from './FileCustomerProgress';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
async function render(progress){
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileCustomerProgress progress={progress}
  items={[{state:'working',name:{en:'ECU Stage 1',el:'ECU Στάδιο 1'}}]} language="en"/>));
 return{container,root};
}

test('customer view never reveals WinOLS, match failures or internal target',async()=>{
 const{container,root}=await render({stage:'processing',delivery:{
  status:'being_confirmed',estimated_by:null,estimated_from:null}});
 const text=container.textContent;
 expect(text).toContain('Your file is being processed');
 expect(text).toContain('ECU Stage 1');
 expect(text).toContain('confirming the delivery estimate');
 expect(text.toLowerCase()).not.toContain('winols');
 expect(text.toLowerCase()).not.toContain('match');
 expect(container.querySelector('[data-testid="delivery-window"]')).toBeNull();
 await act(async()=>root.unmount());container.remove();
});

test('customer sees a conservative delivery window as an estimate, never a guarantee',async()=>{
 const{container,root}=await render({stage:'received_by_technician',delivery:{
  status:'estimated',estimated_from:'2026-11-26T12:00:00+00:00',
  estimated_by:'2026-11-27T00:00:00+00:00'}});
 expect(container.textContent).toContain('File received by technician');
 expect(container.querySelector('[data-testid="delivery-window"]')).not.toBeNull();
 expect(container.textContent).toContain('not a guaranteed delivery time');
 await act(async()=>root.unmount());container.remove();
});

test('expired estimates are hidden and the user is told the team is updating',async()=>{
 const{container,root}=await render({stage:'additional_review',delivery:{
  status:'needs_update',estimated_by:null,estimated_from:null}});
 expect(container.querySelector('[data-testid="delivery-window"]')).toBeNull();
 expect(container.textContent).toContain('original estimate needs updating');
 expect(container.textContent.toLowerCase()).not.toContain('winols');
 await act(async()=>root.unmount());container.remove();
});

test('a completed order shows readiness without a future delivery promise',async()=>{
 const{container,root}=await render({stage:'ready',delivery:{
  status:'completed',estimated_from:null,estimated_by:null}});
 expect(container.textContent).toContain('File ready for download');
 expect(container.querySelector('[data-testid="file-customer-delivery-estimate"]')).toBeNull();
 await act(async()=>root.unmount());container.remove();
});

test('a stale order refresh withholds an old delivery prediction',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileCustomerProgress language="en" stale items={[]}
  progress={{stage:'processing',delivery:{
   status:'estimated',estimated_from:'2026-11-25T12:00:00+00:00',
   estimated_by:'2026-11-26T00:00:00+00:00'}}}/>));
 expect(container.querySelector('[data-testid="delivery-window"]')).toBeNull();
 expect(container.textContent).toContain('Current status could not be verified');
 expect(container.querySelector('.rteq-file-engine').classList.contains('is-paused')).toBe(true);
 await act(async()=>root.unmount());container.remove();
});
