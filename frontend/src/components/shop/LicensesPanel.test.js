import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {LicensesPanel} from './LicensesPanel';
import {api} from '../../api';
import {useApp} from '../../context';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:jest.fn()}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect)=>require('react').useEffect(effect,[])}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=>require('react').createElement('a',{href:to,...props},children)}));
jest.mock('./DirectoriesPanel',()=>({DirectoriesPanel:()=>null}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Badge:({value})=>ReactLib.createElement('span',null,value),Button:({children,variant,...props})=>ReactLib.createElement('button',props,children),DateText:({value})=>ReactLib.createElement('time',null,value)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('Shop license workspace shows scoped Customer 360 records and links to the canonical license profile',async()=>{
 useApp.mockReturnValue({language:'en',user:{permissions:['shop.licenses.view','customer.read','licenses.read']},error:jest.fn()});
 api.mockResolvedValue({items:[{
  id:'license-1',kind:'updates',tool_id:'device/a',name:'Annual updates',customer_id:'customer 1',customer_name:'Workshop One',
  starts_at:'2026-01-01T00:00:00Z',ends_at:'2027-01-01T00:00:00Z',effective_status:'active',purchase_reference:'INV-1',
 }],total:1,skip:0,limit:50,has_more:false});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<LicensesPanel/>);await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/shop/management/licenses?kind=all&status=&q=&skip=0&limit=50');
 expect(container.querySelector('[data-testid="shop-license-record-license-1"]').textContent).toContain('Workshop One');
 expect(container.querySelector('[data-testid="shop-license-open-customer-license-1"]').getAttribute('href')).toBe('/workspace/customers/customer%201?section=licenses&license=updates&tool=device%2Fa');
 expect(container.textContent).toContain('Provider activation is not claimed here');
 await act(async()=>root.unmount());
});
