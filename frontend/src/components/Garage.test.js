import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import Garage,{Renewals,jobPayload} from './Garage';
import {browsePath} from './VehiclePicker';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('react-router-dom',()=>({Link:({to,children})=><a href={to}>{children}</a>}));
jest.mock('./Elements',()=>({
 Button:({variant,...props})=><button {...props}/>,Field:({label,children})=><label>{label}{children}</label>,
 Modal:({children})=><div>{children}</div>,Notice:({children})=><div>{children}</div>,
}));
jest.mock('./customer360/RecordsPanel',()=>({RecordsPanel:({vehicleActions})=><div id="car">{vehicleActions({id:'v',make:'DAF',model:'XF'})}</div>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
beforeEach(()=>{node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);});
afterEach(async()=>{await act(async()=>root.unmount());node.remove();api.mockReset();});

test('read-only workshop can inspect history without editing jobs or seeing restricted file actions',async()=>{
 api.mockImplementation(async path=>path.endsWith('/overview')?{open_jobs:[],can_write:false}:{jobs:[],tickets:[{id:'one',ticket_no:'T1'}]});
 await act(async()=>root.render(<Garage cid="mine" version={1}/>));
 await act(async()=>node.querySelector('#car button').click());
 expect(api).toHaveBeenCalledWith('/garage/mine/vehicles/v');
 expect(node.textContent).not.toContain('Add job');
 expect(node.textContent).not.toContain('Request file service');
 expect(node.querySelector('a[href="/portal/support/one"]')).not.toBeNull();
});
test('renewal reminder links to a request and makes no purchase',async()=>{
 api.mockResolvedValue({items:[{name:'Cover',id:'a',kind:'support-licenses',ends_at:'2026-01-01',state:'expired'}]});
 await act(async()=>root.render(<Renewals cid="mine" canRequest/>));
 expect(node.querySelector('a').getAttribute('href')).toBe('/portal/support/new');
 expect(api.mock.calls).toEqual([['/portal/licence-renewals?customer_id=mine&days=30&skip=0']]);
});
test('job payload cannot reassign ownership or parent vehicle',()=>{
 const values=jobPayload({title:'Visit',customer_id:'other',vehicle_id:'other',mileage_km:'250',due:'',record_version:2});
 expect(values).not.toHaveProperty('customer_id');expect(values).not.toHaveProperty('vehicle_id');
 expect(values.mileage_km).toBe(250);expect(values.due).toBeNull();expect(values.record_version).toBe(2);
});
test('catalogue query keeps filters when paging past 500 models',()=>{
 expect(browsePath('models','XG+',11,'daf','truck')).toBe('/tuning-catalog/browse/models?page=11&q=XG%2B&parent=daf&vehicle_type=truck');
});
