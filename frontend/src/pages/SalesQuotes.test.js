import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import SalesQuotes from './SalesQuotes';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
 user:{id:'rep-1',roles:['sales_rep'],permissions:['sales.quotes.view','sales.quotes.create','sales.quotes.edit']},
 language:'en',local:value=>typeof value==='string'?value:value?.en||'',error:jest.fn(),
})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn(),error:jest.fn()}}));
jest.mock('../components/sales/QuoteCommercialTerms',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const React=require('react');
 return {
  Badge:({value})=>React.createElement('span',null,value),
  Button:({children,...props})=>React.createElement('button',props,children),
  DateText:({value})=>React.createElement('span',null,value),
  Empty:({title})=>React.createElement('div',null,title),
  Field:({label,children})=>React.createElement('label',null,label,children),
  Modal:({open,children})=>open?React.createElement('div',null,children):null,
  PageHeading:({title})=>React.createElement('header',null,title),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const quote={
 id:'quote-1',title:'Workshop proposal',company_name:'Example Ltd',owner_user_id:'rep-1',created_by:'rep-1',
 status:'approved',customer_response_status:'pending',delivery_status:'sent',version:1,
 updated_at:'2026-10-24T10:00:00+00:00',valid_until:'2026-11-30',currency:'EUR',
 subtotal_minor:20000,discount_minor:0,net_subtotal_minor:20000,lines:[],alternatives:[],
};

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockImplementation(path=>{
  if(path.startsWith('/sales/quotes?'))return Promise.resolve({items:[quote],total:1});
  if(path==='/sales/products?channel=staff')return Promise.resolve([]);
  if(path==='/sales/opportunities?')return Promise.resolve({items:[],total:0});
  return Promise.resolve([]);
 });
});

test('Sales can see and filter quotes waiting for a customer response',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesQuotes/>);await flush();});

 expect(container.querySelector('[data-testid="sales-quote-response-quote-1"]').textContent).toContain('Awaiting customer');
 const filter=container.querySelector('[data-testid="sales-quote-response-filter"]');
 await act(async()=>{filter.value='pending';filter.dispatchEvent(new Event('change',{bubbles:true}));await flush();});
 expect(api).toHaveBeenCalledWith('/sales/quotes?response_status=pending');

 await act(async()=>{root.unmount();});container.remove();
});
