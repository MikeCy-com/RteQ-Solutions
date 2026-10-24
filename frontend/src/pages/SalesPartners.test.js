import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import SalesPartners from './SalesPartners';

jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn(),user:{permissions:['sales.partners.manage'],roles:[]}})}));
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children)};
});
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Empty:({title='No records'})=>ReactLib.createElement('p',null,title),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  Modal:({title,children})=>ReactLib.createElement('section',{'data-testid':'modal'},ReactLib.createElement('h2',null,title),children),
  Notice:({children})=>ReactLib.createElement('aside',null,children),
  PageHeading:({title,action})=>ReactLib.createElement('header',null,title,action),
 };
});
jest.mock('../components/customer360/FinancePanel',()=>({money:(minor,currency)=>`${(minor/100).toFixed(2)} ${currency}`}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('staff can review partner quote requests without converting them into orders',async()=>{
 const row={id:'request-1',request_no:'PQR-2026-ABCD1234',organization_id:'org-1',organization_name:'Workshop Ltd',status:'submitted',revision:1,currency:'EUR',subtotal_estimate_minor:5000,items:[{title:'Diagnostic tool',sku:'TOOL-1',quantity:2,line_total_minor:5000,currency:'EUR'}]};
 api.mockImplementation((path,method,body)=>{
  if(path==='/sales/partners?'||path==='/sales/partners?status=')return Promise.resolve([]);
  if(path==='/sales/products?channel=dealer')return Promise.resolve([]);
  if(path==='/sales/partners/requests?')return Promise.resolve([row]);
  if(path==='/sales/partners/requests/request-1/decision'&&method==='POST')return Promise.resolve({...row,status:body.status,revision:2});
  return Promise.reject(new Error(`Unexpected request: ${path}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SalesPartners/>);await Promise.resolve();await Promise.resolve();});
 expect(container.textContent).toContain('PQR-2026-ABCD1234');
 expect(container.textContent).toContain('Workshop Ltd');
 expect(container.textContent).toContain('indicative pre-tax snapshot');
 await act(async()=>{container.querySelector('[data-testid="partner-quote-reviewing-request-1"]').click();});
 await act(async()=>{container.querySelector('[data-testid="modal"] button:last-child').click();await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/sales/partners/requests/request-1/decision','POST',{revision:1,status:'reviewing',response_note:''});
 await act(async()=>root.unmount());
});

test('Sales Manager creates a formal quote from a reviewed partner request',async()=>{
  const row={id:'request-2',request_no:'PQR-2026-XYZ12345',organization_id:'org-2',organization_name:'Dealer Ltd',status:'reviewing',revision:4,currency:'EUR',subtotal_estimate_minor:8000,items:[{title:'Workshop tool',sku:'TOOL-2',quantity:1,line_total_minor:8000,currency:'EUR'}]};
  api.mockImplementation((path,method,body)=>{
    if(path==='/sales/partners?'||path==='/sales/partners?status=')return Promise.resolve([]);
    if(path==='/sales/products?channel=dealer')return Promise.resolve([]);
    if(path==='/sales/partners/requests?')return Promise.resolve([row]);
    if(path==='/sales/partners/requests/request-2/create-quote'&&method==='POST')return Promise.resolve({quote:{id:'quote-2',quote_no:'PQ-2026-12345678',status:'draft'},request:{...row,status:'responded'}});
    return Promise.reject(new Error(`Unexpected request: ${path}`));
  });
  const container=document.createElement('div'),root=createRoot(container);
  await act(async()=>{root.render(<SalesPartners/>);await Promise.resolve();await Promise.resolve();});
  const create=container.querySelector('[data-testid="partner-quote-create-formal-request-2"]');
  expect(create).not.toBeNull();
  await act(async()=>{create.click();await Promise.resolve();await Promise.resolve();});
  expect(api).toHaveBeenCalledWith('/sales/partners/requests/request-2/create-quote','POST',{revision:4});
  expect(api).toHaveBeenCalledWith('/sales/partners/requests?');
  await act(async()=>root.unmount());
});
