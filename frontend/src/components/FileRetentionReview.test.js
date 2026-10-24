import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import FileRetentionReview from './FileRetentionReview';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({error:jest.fn(),language:'en'})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children)};
});
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Empty:({title})=>ReactLib.createElement('div',null,title),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('lists pending files, links to their record, and records retain-only review',async()=>{
 api.mockImplementation((path,method)=>{
  if(path==='/admin/file-retention/review/page?limit=100')return Promise.resolve({items:[
   {id:'asset-1',asset_kind:'file_asset',order_id:'order-1',original_filename:'working.bin',category:'working_version',status:'clean',size:4096,created_at:'2026-10-23T10:00:00Z'},
  ],next_cursor:'cursor-2'});
  if(path==='/admin/file-retention/review/page?limit=100&cursor=cursor-2')return Promise.resolve({items:[
   {id:'attachment-2',asset_kind:'ticket_attachment',ticket_id:'ticket-2',original_filename:'diagnostic.pdf',category:'support_attachment',status:'quarantined',size:8192,created_at:'2026-10-24T10:00:00Z'},
  ],next_cursor:null});
  if(path==='/admin/file-retention/file_asset/asset-1/review'&&method==='POST')return Promise.resolve({ok:true,retention_review_decision:'retain'});
  return Promise.reject(new Error(`Unexpected request: ${path} ${method}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<FileRetentionReview/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="retention-row-asset-1"]')).not.toBeNull();
 expect(container.querySelector('a[href="/workspace/files/order-1"]')).not.toBeNull();
 expect(container.textContent).toContain('No automatic deletion runs');
 await act(async()=>{container.querySelector('[data-testid="file-retention-load-more"]').click();await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="retention-row-attachment-2"]')).not.toBeNull();
 expect(api).toHaveBeenCalledWith('/admin/file-retention/review/page?limit=100&cursor=cursor-2');
 await act(async()=>{container.querySelector('[data-testid="retention-review-asset-1"]').click();await Promise.resolve();});
 expect(container.querySelector('[data-testid="retention-review-reason"]')).not.toBeNull();
 await act(async()=>root.unmount());
});
