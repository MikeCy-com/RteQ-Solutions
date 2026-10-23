import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import SalesOrders from './SalesOrders';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
  language:'en',t:key=>key,error:jest.fn(),
  user:{id:'manager-1',roles:['sales_manager'],permissions:['sales.quotes.view']},
})}));
jest.mock('../components/Elements',()=>{
 const React=require('react');
 return {
  Badge:({value})=>React.createElement('span',null,value),
  Button:({children,...props})=>React.createElement('button',props,children),
  DateText:({value})=>React.createElement('span',null,value),
  Empty:({title,detail})=>React.createElement('div',null,title,detail),
  Modal:({open,children})=>open?React.createElement('div',null,children):null,
  Notice:({children})=>React.createElement('div',null,children),
  PageHeading:({title,subtitle})=>React.createElement('header',null,title,subtitle),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const order={
 id:'sales-order-1',source_quote_id:'quote-1',source_quote_version:2,source_quote_option_title:'Premium package',
 customer_id:'customer-1',title:'Workshop proposal',company_name:'Example Ltd',
 status:'pending_tax_review',tax_status:'pending_review',payment_status:'not_requested',
 fulfillment_status:'blocked_pending_tax_review',currency:'EUR',subtotal_minor:24000,
 discount_minor:1000,net_subtotal_minor:23000,accepted_at:'2026-10-24T10:00:00+00:00',
 lines:[{title:'Workshop tool',sku:'TOOL-1',quantity:2,unit_price_minor:12000,subtotal_minor:24000}],
 commercial_terms:{payment_terms:'Due after tax review',delivery_terms:'Dispatch after confirmation'},
};

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockImplementation(path=>Promise.resolve(path.includes('/sales/orders/sales-order-1')?order:{items:[order],total:1}));
});

test('Sales can review accepted direct orders while payment and fulfillment remain gated',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesOrders/>);await flush();});

 expect(container.textContent).toContain('Sales orders');
 expect(container.textContent).toContain('Workshop proposal');
 expect(container.textContent).toContain('Payment, invoicing, financial posting');
 expect(api).toHaveBeenCalledWith(expect.stringContaining('/sales/orders?page=1&page_size=25'));

 await act(async()=>{container.querySelector('[data-testid="sales-order-open-sales-order-1"]').click();await flush();});
 expect(document.body.querySelector('[data-testid="sales-order-detail"]')).not.toBeNull();
 expect(document.body.textContent).toContain('Workshop tool');
 expect(document.body.textContent).toContain('Selected package: Premium package');
 expect(document.body.textContent).toContain('blocked_pending_tax_review');
 expect(document.body.textContent).toContain('Due after tax review');
 expect(document.body.textContent).toContain('This view is read-only while tax treatment is pending');

 await act(async()=>{root.unmount();});container.remove();
});
