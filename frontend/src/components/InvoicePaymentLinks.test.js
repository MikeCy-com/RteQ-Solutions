import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import InvoicePaymentLinks from './InvoicePaymentLinks';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({onClose})=>ReactLib.createElement('button',{type:'button',onClick:onClose},'Close'),
  Modal:({open,children})=>open?ReactLib.createElement('div',{role:'dialog'},children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('creates a fixed amount link for the issued invoice and refreshes link history',async()=>{
 const link={id:'link-1',invoice_id:'invoice-1',invoice_no:'INV-2026-000001',customer_id:'customer-1',amount_minor:1250,currency:'EUR',status:'open',expires_at:'2026-10-26T10:00:00+00:00'};
 api.mockImplementation((path,method='GET')=>{
  if(path==='/finance/accounting/invoices/invoice-1/payment-links'&&method==='GET')return Promise.resolve(api.mock.calls.length>1?[link]:[]);
  if(path==='/finance/accounting/invoices/invoice-1/payment-links'&&method==='POST')return Promise.resolve({payment_link:link,checkout_url:'https://checkout.stripe.com/c/pay/link-1'});
  return Promise.reject(new Error(`Unexpected request: ${path} ${method}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<InvoicePaymentLinks invoice={{id:'invoice-1',invoice_no:'INV-2026-000001',customer_id:'customer-1'}} canManage/>);});
 await act(async()=>{container.querySelector('[data-testid="invoice-payment-links-invoice-1"]').click();await Promise.resolve();});
 const amount=container.querySelector('[data-testid="payment-link-amount"]');
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(amount,'12.50');amount.dispatchEvent(new Event('input',{bubbles:true}));});
 await act(async()=>{container.querySelector('[data-testid="payment-link-create"]').closest('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();await Promise.resolve();});
 const createCall=api.mock.calls.find(call=>call[0]==='/finance/accounting/invoices/invoice-1/payment-links'&&call[1]==='POST');
 expect(createCall?.[2].amount_minor).toBe(1250);
 expect(createCall?.[2].expires_at).toMatch(/Z$/);
 expect(createCall?.[3]['Idempotency-Key']).toBeTruthy();
 expect(container.querySelector('[data-testid="payment-link-url"]')?.value).toBe('https://checkout.stripe.com/c/pay/link-1');
 expect(container.querySelector('[data-testid="payment-link-row-link-1"]')?.textContent).toContain('open');
 await act(async()=>root.unmount());
});
