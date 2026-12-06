import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import FileScanReview from './FileScanReview';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,variant,...props})=>ReactLib.createElement('button',{type:'button',...props},children),
  Empty:({title})=>ReactLib.createElement('p',null,title),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,
   ReactLib.createElement('button',{type:'button',onClick:onClose},'Cancel'),
   ReactLib.createElement('button',{type:'submit',disabled:busy},'Confirm')),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const health=(ready)=>({
 scanner_ready:ready,backlog:7,expired_leases:1,
 oldest_queued_at:'2026-11-24T08:00:00+00:00',
 states:{pending:3,pending_retry:2,processing:2,failed:1,processed:14,skipped:0},
});
const failed=[{
 id:'scan-1',asset_id:'asset-1',asset_kind:'customer_document',
 failed_at:'2026-11-24T08:00:00+00:00',attempts:8,last_error_code:'ScannerUnavailable',
 manual_retry_count:1,manual_retry_limit:3,retryable:true,
}];

async function mount(ready){
 api.mockImplementation(path=>path.includes('dead-letters')?Promise.resolve(failed)
  :path==='/admin/file-scan-jobs/summary'?Promise.resolve(health(ready))
  :Promise.reject(new Error('Unexpected API call: '+path)));
 const node=document.createElement('div');
 document.body.appendChild(node);
 const root=createRoot(node);
 await act(async()=>{root.render(<FileScanReview/>);await Promise.resolve();});
 return {node,root};
}
afterEach(()=>{api.mockReset();document.body.innerHTML='';});

test('admin sees queue counts and file kind without private filenames',async()=>{
 const {node,root}=await mount(true);
 expect(node.querySelector('[data-testid="file-scan-backlog"]').textContent).toBe('7');
 expect(node.textContent).toContain('Expired leases');
 expect(node.textContent).toContain('customer_document');
 expect(node.textContent).not.toContain('storage_path');
 expect(node.querySelector('[data-testid="retry-file-scan-scan-1"]').disabled).toBe(false);
 await act(async()=>root.unmount());
});

test('failed scan retry is disabled if scanner is unavailable',async()=>{
 const {node,root}=await mount(false);
 expect(node.textContent).toContain('The file-scanning service is unavailable. Files remain quarantined.');
 expect(node.querySelector('[data-testid="retry-file-scan-scan-1"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});
