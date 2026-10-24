import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import SalesWorkspace from './SalesWorkspace';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
 user:{id:'rep-1',roles:['sales_rep'],permissions:['sales.view','sales.opportunities.view','sales.quotes.view']},
 language:'en',local:value=>typeof value==='string'?value:value?.en||'',error:jest.fn(),
})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=>require('react').createElement('a',{href:to,...props},children)}));
jest.mock('sonner',()=>({toast:{success:jest.fn(),error:jest.fn()}}));
jest.mock('./SalesTasks',()=>()=>null);
jest.mock('../components/sales/SalesTargetsPanel',()=>()=>null);
jest.mock('../components/sales/OpportunityPaidOrders',()=>()=>null);
jest.mock('../components/sales/SalesFollowUpReport',()=>()=>null);
jest.mock('../components/sales/SalesProductPerformance',()=>()=>null);
jest.mock('../components/sales/SalesPartnerPerformance',()=>()=>null);
jest.mock('../components/sales/SalesClosedOutcomes',()=>()=>null);
jest.mock('../components/sales/WebsiteLeadInbox',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const React=require('react');
 return {
  Button:({children,...props})=>React.createElement('button',props,children),
  DateText:({value})=>React.createElement('span',null,value),
  Empty:({title})=>React.createElement('div',null,title),
  Field:({label,children})=>React.createElement('label',null,label,children),
  Modal:({open,children})=>open?React.createElement('div',null,children):null,
  PageHeading:({title,action})=>React.createElement('header',null,title,action),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockImplementation(path=>{
  if(path==='/sales/opportunities?')return Promise.resolve([]);
  if(path==='/sales/dashboard')return Promise.resolve({stages:{},pipeline_by_source:{},quote_outcomes:{sent_quote_count:16,accepted_quote_count:1,declined_quote_count:1,pending_quote_response_count:14,quote_conversion_rate_percentage:6.3,quote_response_rate_percentage:12.5}});
  if(path==='/sales/products')return Promise.resolve([]);
  if(path==='/sales/stages')return Promise.resolve({stages:[
   {key:'new',label_en:'New',label_el:'Νέο',outcome:'open'},
   {key:'won',label_en:'Won',label_el:'Κερδισμένη',outcome:'won'},
   {key:'lost',label_en:'Lost',label_el:'Χαμένη',outcome:'lost'},
  ],revision:1});
  if(path==='/sales/quotes?response_status=pending&page_size=1')return Promise.resolve({items:[],total:2});
  return Promise.resolve([]);
 });
});

test('Sales representative dashboard highlights and links to quotes awaiting a customer response',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesWorkspace/>);await flush();await flush();});

 const followUp=container.querySelector('[data-testid="sales-quotes-awaiting-response"]');
 expect(followUp).not.toBeNull();
 expect(followUp.textContent).toContain('Quotes awaiting customer response');
 expect(followUp.textContent).toContain('2');
 expect(followUp.querySelector('a').getAttribute('href')).toBe('/workspace/sales/quotes?response_status=pending');
 expect(api).toHaveBeenCalledWith('/sales/quotes?response_status=pending&page_size=1');

 const outcomes=container.querySelector('[data-testid="sales-quote-conversion"]');
 expect(outcomes).not.toBeNull();
 expect(outcomes.textContent).toContain('6.3%');
 expect(outcomes.textContent).toContain('12.5%');
 expect(outcomes.textContent).toContain('14');

 await act(async()=>{root.unmount();});container.remove();
});
