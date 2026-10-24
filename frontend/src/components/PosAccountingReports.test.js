import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import PosAccountingReports from './PosAccountingReports';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({user:{permissions:['pos.read','pos.report.read']},error:jest.fn(),language:'en'})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Empty:({title})=>ReactLib.createElement('div',null,title||'empty'),
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('accounting displays POS terminal and cashier shift reports',async()=>{
 api.mockImplementation(path=>path==='/pos/terminals'?Promise.resolve([
  {id:'terminal-1',name:'Shop till',location_name:'Nicosia',status:'active',last_seen_at:'2026-10-24T09:00:00Z'},
 ]):path==='/pos/shifts?status=all&limit=100'?Promise.resolve([
  {id:'shift-1',terminal_id:'terminal-1',status:'closed',opened_at:'2026-10-24T08:00:00Z',closed_at:'2026-10-24T16:00:00Z',cash_sales_minor:12500,cash_in_minor:0,cash_out_minor:1000,expected_cash_minor:11500,counted_cash_minor:11500},
 ]):Promise.reject(new Error('Unexpected request: '+path)));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<PosAccountingReports/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="accounting-pos-terminal-terminal-1"]')?.textContent).toContain('Nicosia');
 expect(container.querySelector('[data-testid="accounting-pos-shift-shift-1"]')?.textContent).toContain('125.00');
 await act(async()=>root.unmount());
});
