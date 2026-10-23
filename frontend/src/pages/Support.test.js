import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import Support from './Support';

jest.mock('../api',()=>({api:jest.fn(),uploadFile:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({t:key=>key,error:jest.fn(),user:{id:'support-1',permissions:['support.read','support.write','support.assign']}})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),useLocation:()=>({pathname:'/workspace/support'})};
});
jest.mock('../components/SupportRoutingRules',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Empty:()=>ReactLib.createElement('div',null,'empty'),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
  PageHeading:({title,action})=>ReactLib.createElement('header',null,title,action),
  SearchInput:()=>null,
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('staff ticket form loads only the selected customer vehicles and tools as optional context',async()=>{
 api.mockImplementation(path=>{
  if(path==='/support/tickets')return Promise.resolve([]);
  if(path==='/customers')return Promise.resolve([{id:'customer-1',business_name:'Example garage'}]);
  if(path==='/support/ticket-options?customer_id=customer-1')return Promise.resolve({
   vehicles:[{id:'vehicle-1',year:2022,make:'BMW',model:'M3',engine:'S58'}],
   tools:[{id:'tool-1',name:'Bench tool',brand:'RTEQ',sku:'RT-01'}],
  });
  return Promise.reject(new Error(`Unexpected request: ${path}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<Support/>);await Promise.resolve();await Promise.resolve();});
 await act(async()=>{container.querySelector('[data-testid="new-ticket-button"]').click();await Promise.resolve();});
 const customer=container.querySelector('[data-testid="ticket-customer"]');
 await act(async()=>{customer.value='customer-1';customer.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/support/ticket-options?customer_id=customer-1');
 expect(container.querySelector('[data-testid="ticket-attachments-input"]')?.getAttribute('accept')).toContain('.pdf');
 expect(container.querySelector('[data-testid="ticket-vehicle"] option[value="vehicle-1"]')?.textContent).toContain('BMW M3');
 expect(container.querySelector('[data-testid="ticket-tool"] option[value="tool-1"]')?.textContent).toContain('Bench tool');
 await act(async()=>root.unmount());
});
