import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import OperationalHealth from './OperationalHealth';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children)};
});
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,variant,...props})=>ReactLib.createElement('button',props,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const sample={
 generated_at:'2026-11-24T10:00:00+00:00',
 services:{
  storage:{status:'ready',backend:'local'},
  scanner:{status:'available'},
  email:{status:'configured'},
 },
 counters:{api_errors_5m:3,auth_failures_10m:2,failed_payment_events:1,failed_file_scans:4},
 queues:{
  email:{count:5,oldest_at:'2026-11-24T09:00:00+00:00'},
  ai:{count:0,oldest_at:null},
  file_scans:{count:6,oldest_at:'2026-11-24T09:30:00+00:00',status:'attention'},
  report_exports:{count:0,oldest_at:null},
  payment_webhooks:{count:1,oldest_at:'2026-11-24T09:45:00+00:00'},
 }
};

async function mount(){
 const node=document.createElement('div');
 document.body.appendChild(node);
 const root=createRoot(node);
 await act(async()=>{root.render(<OperationalHealth/>);await Promise.resolve();});
 return {root,node};
}
afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

test('renders aggregate health, error counts and workflow links without leaking private data',async()=>{
 api.mockResolvedValue(sample);
 const {root,node}=await mount();
 expect(api).toHaveBeenCalledWith('/admin/operational-health');
 expect(node.querySelector('[data-testid="operational-health-service-storage"]').textContent).toContain('Ready');
 expect(node.querySelector('[data-testid="operational-health-service-email"]').textContent).toContain('not delivery-tested');
 expect(node.querySelector('[data-testid="operational-health-counter-failed_file_scans"]').textContent).toContain('4');
 expect(node.querySelector('[data-testid="operational-health-queue-file_scans"]').textContent).toContain('6');
 expect(node.querySelector('[data-testid="operational-health-attention-file_scans"]').textContent).toContain('Needs review');
 expect(node.querySelector('a[href="/workspace/settings?tab=integrations&integration=file_scans"]')).not.toBeNull();
 expect(node.textContent).not.toContain('private@example.com');
 await act(async()=>root.unmount());
 node.remove();
});

test('does not claim external unverified storage is healthy',async()=>{
 api.mockResolvedValue({...sample,services:{...sample.services,storage:{backend:'emergent',status:'unverified'}}});
 const {root,node}=await mount();
 expect(node.querySelector('[data-testid="operational-health-service-storage"]').textContent).toContain('not verified');
 await act(async()=>root.unmount());
 node.remove();
});

test('a failed refresh shows a warning and does not replace the last confirmed health',async()=>{
 api.mockResolvedValueOnce(sample).mockRejectedValueOnce(new Error('No connection'));
 const {root,node}=await mount();
 await act(async()=>{
  node.querySelector('[data-testid="operational-health-refresh"]').click();
  await Promise.resolve();await Promise.resolve();
 });
 expect(node.querySelector('[data-testid="operational-health-failure"]').textContent).toContain('outdated');
 expect(node.querySelector('[data-testid="operational-health-counter-failed_file_scans"]').textContent).toContain('4');
 await act(async()=>root.unmount());
 node.remove();
});

test('background refresh pauses while the browser tab is hidden',async()=>{
 jest.useFakeTimers();
 const descriptor=Object.getOwnPropertyDescriptor(document,'visibilityState');
 Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
 api.mockResolvedValue(sample);
 try{
  const {root,node}=await mount();
  await act(async()=>{jest.advanceTimersByTime(90000);await Promise.resolve();});
  expect(api).toHaveBeenCalledTimes(1);
  await act(async()=>root.unmount());
  node.remove();
 }finally{
  if(descriptor)Object.defineProperty(document,'visibilityState',descriptor);
  jest.useRealTimers();
 }
});
