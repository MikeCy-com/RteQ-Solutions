import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import ShopCustomerOrders from './ShopCustomerOrders';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
 language:'en',user:{id:'customer-user',roles:['customer'],customer_ids:['customer-1']},error:jest.fn(),
})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect)=>require('react').useEffect(effect,[])}));
jest.mock('react-router-dom',()=>({
 Link:({children,to})=>require('react').createElement('a',{href:to},children),
 Navigate:()=>null,
 useSearchParams:()=>[new URLSearchParams(),jest.fn()],
}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../components/shop/ShipmentPanel',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const React=require('react');
 return {
  Badge:({value})=>React.createElement('span',null,value),
  Button:({children,...props})=>React.createElement('button',props,children),
  DateText:({value})=>React.createElement('span',null,value),
  Empty:({title})=>React.createElement('div',null,title),
  Field:({label,children})=>React.createElement('label',null,label,children),
  FormActions:()=>null,
  Modal:({open,children})=>open?React.createElement('div',null,children):null,
  Notice:({children})=>React.createElement('div',null,children),
  PageHeading:({title})=>React.createElement('header',null,title),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const directOrder={
 id:'sales-order-1',order_no:'sales-order-1',created_at:'2026-10-24T10:00:00+00:00',
 items:[{title:'Premium tool',sku:'PREMIUM',quantity:1,unit_price_minor:45000,line_total_minor:45000}],
 currency:'EUR',payment_status:'not_requested',fulfilment_status:'blocked_pending_tax_review',
 status:'pending_tax_review',tax_status:'pending_review',is_sales_order:true,
 sales_order_option_title:'Premium package',subtotal_minor:45000,discount_minor:5000,
 tax_minor:null,shipping_minor:null,total_minor:null,net_subtotal_minor:40000,
 return_request_eligible:false,
};

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockImplementation(path=>Promise.resolve(path==='/shop/customer/orders'?[directOrder]:[]));
});

test('customer sees accepted direct Sales order with pending tax and no payment or return action',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<ShopCustomerOrders/>);await flush();});

 const row=container.querySelector('[data-testid="shop-customer-order-sales-order-1"]');
 expect(row).not.toBeNull();
 expect(row.textContent).toContain('Pending tax review');
 expect(row.textContent).toContain('not_requested');
 expect(container.querySelector('[data-testid="request-shop-return-sales-order-1"]')).toBeNull();

 await act(async()=>{container.querySelector('[data-testid="shop-customer-order-details-sales-order-1"]').click();});
 expect(container.textContent).toContain('RTEQ is reviewing tax treatment');
 expect(container.textContent).toContain('Selected package: Premium package');
 expect(container.textContent).toContain('Net before VAT: €400.00');
 expect(container.textContent).toContain('No payment has been requested');
 expect(api).toHaveBeenCalledWith('/shop/customer/orders');

 await act(async()=>{root.unmount();});container.remove();
});

test('paid orders show per-licence progress separately from shipping',async()=>{
 const order={...directOrder,id:'mixed',is_sales_order:false,payment_status:'paid',fulfilment_status:'shipped',
  licence_progress:{state:'partial',entries:[
   {name:'Annual updates',device:true,state:'renewed',at:'2026-03-01',ends_at:'2027-03-01'},
   {name:'Support',device:false,state:'pending'}
  ]}};
 api.mockImplementation(path=>Promise.resolve(path==='/shop/customer/orders'?[order]:[]));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<ShopCustomerOrders/>);});
 expect(container.querySelector('[data-testid="activation-mixed"]').textContent).toContain('Partially activated');
 expect(container.textContent).toContain('shipped');
 await act(async()=>container.querySelector('[data-testid="shop-customer-order-details-mixed"]').click());
 const progress=container.querySelector('[data-testid="order-activation"]');
 expect(progress.textContent).toContain('Expiry at issue');
 expect(progress.textContent).toContain('Awaiting activation');
 expect(progress.textContent).toContain('Renewed');
 await act(async()=>root.unmount());
});
