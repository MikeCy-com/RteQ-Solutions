import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import {StorageReadiness} from './SuperAdminOverview';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('./OperationalHealth',()=>()=>null);
jest.mock('react-router-dom',()=>({Link:()=>null}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
beforeEach(()=>{node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);});
afterEach(async()=>{await act(async()=>root.unmount());node.remove();api.mockReset();});

test('manual check distinguishes database access and indexes without polling or keeping stale results',async()=>{
 api.mockResolvedValueOnce({restricted:true,checks:{editor_recovery:'ready',workshop_jobs:'access'},checked:'2026-01-01'})
    .mockRejectedValueOnce(new Error('private database details'));
 await act(async()=>root.render(<StorageReadiness el={false}/>));
 expect(api).not.toHaveBeenCalled();
 await act(async()=>node.querySelector('button').click());
 expect(api.mock.calls).toEqual([['/admin/storage-readiness']]);
 expect(node.textContent).toContain('Checks passed');
 expect(node.textContent).toContain('Review database permissions');
 await act(async()=>node.querySelector('button').click());
 expect(node.querySelector('[role=alert]')).not.toBeNull();
 expect(node.textContent).not.toContain('Checks passed');
 expect(node.textContent).not.toContain('private database');
});

test('missing results cannot appear ready',async()=>{
 api.mockResolvedValue({restricted:false,checks:{editor_recovery:'indexes'},checked:'2026-01-01'});
 await act(async()=>root.render(<StorageReadiness el={false}/>));
 await act(async()=>node.querySelector('button').click());
 expect(node.textContent).toContain('Index checks only');
 expect(node.textContent).toContain('Could not verify');
 expect(node.querySelectorAll('[data-ready=false]')).toHaveLength(3);
});
