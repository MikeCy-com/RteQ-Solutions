import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SuppliersPanel from './SuppliersPanel';
import {api} from '../../api';

let mockPermissions,mockLanguage;
jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:mockLanguage,config:{labels:{}},user:{permissions:mockPermissions}})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../Elements',()=>({
 Button:({children,variant,...props})=><button {...props}>{children}</button>,
 Badge:({value})=><span>{value}</span>,Field:({label,children})=><label>{label}{children}</label>,
 Empty:({title})=><p>{title}</p>,Notice:({children})=><p>{children}</p>,
 Modal:({open,children})=>open?<div role="dialog">{children}</div>:null,
}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const supplier={id:'org1',company_name:'Shared Company',code:'vendor-1',status:'active',revision:1,
 contact_name:'Buyer',contact_email:'buyer@example.com',phone:'',default_currency:'EUR',lead_time_days:7,payment_terms:'30 days',notes:''};
const product={id:'link1',product_id:'p1',product_title:{en:'Diagnostic Tool'},product_sku:'RTEQ-1',
 supplier_sku:'SUP-123',lead_time_days:7,minimum_order_quantity:2,status:'active',revision:1,can_view_cost:false};
let root,container;
beforeEach(()=>{
 mockPermissions=['shop.suppliers.view','shop.suppliers.manage'];mockLanguage='en';
 Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn(()=> 'stable-supplier-request-001')}});
 api.mockReset().mockImplementation(async(path,method='GET')=>{
  if(path.startsWith('/shop/management/suppliers?'))return {items:[supplier],total:30};
  if(path.startsWith('/shop/management/suppliers/org1/products?'))return {supplier,items:[product],total:1};
  if(path.startsWith('/shop/management/suppliers/options/'))return [];
  if(path.includes('/purchase-orders?'))return {items:[],total:0};
  if(path.includes('/invoices?'))return {items:[],total:0,balances:[]};
  if(method==='PATCH')return {...product,revision:2};
  throw new Error('Unexpected test request '+path);
 });
 container=document.createElement('div');root=createRoot(container);
});
afterEach(async()=>{await act(async()=>root.unmount());});
const input=async(selector,value)=>act(async()=>{const element=container.querySelector(selector);Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(element,value);element.dispatchEvent(new Event('input',{bubbles:true}));});
const textarea=async(selector,value)=>act(async()=>{const element=container.querySelector(selector);Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(element,value);element.dispatchEvent(new Event('input',{bubbles:true}));});
const click=async selector=>act(async()=>container.querySelector(selector).click());
const submit=async selector=>act(async()=>container.querySelector(selector).dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));

test('directory omits an empty status filter and supports paginated results',async()=>{
 await act(async()=>root.render(<SuppliersPanel/>));
 const request=new URL(api.mock.calls[0][0],'https://test.invalid');
 expect(request.searchParams.has('status')).toBe(false);
 expect(container.textContent).toContain('Shared Company');
 const next=[...container.querySelectorAll('button')].find(button=>button.textContent==='Next');
 await act(async()=>next.click());
 expect(api.mock.calls.some(([path])=>path.includes('page=2'))).toBe(true);
});

test('opening details hides the directory and a metadata edit omits all protected cost fields',async()=>{
 await act(async()=>root.render(<SuppliersPanel/>));
 await click('[data-testid="supplier-products-org1"]');
 expect(container.querySelector('.supplier-filters')).toBeNull();
 expect(container.querySelector('[data-testid="supplier-detail"]')).not.toBeNull();
 await click('[data-testid="supplier-link-edit-link1"]');
 expect(container.querySelector('[data-testid="supplier-product-cost"]')).toBeNull();
 await input('[data-testid="supplier-product-sku"]','SUP-456');
 await textarea('[data-testid="supplier-product-reason"]','Updated supplier reference');
 await submit('[data-testid="supplier-product-form"]');
 const call=api.mock.calls.find(([,method])=>method==='PATCH');
 expect(call[0]).toBe('/shop/management/suppliers/org1/products/link1');
 expect(call[2]).toMatchObject({supplier_sku:'SUP-456',revision:1,reason:'Updated supplier reference'});
 expect(call[2]).not.toHaveProperty('quoted_cost_minor');expect(call[2]).not.toHaveProperty('cost_currency');
});

test('creating a company-backed supplier reuses its request key after a lost response',async()=>{
 let attempts=0;const base=api.getMockImplementation();
 api.mockImplementation(async(path,method,body,headers)=>{
  if(path==='/shop/management/suppliers'&&method==='POST'){
   if(++attempts===1)throw new Error('Connection interrupted');
   return {...supplier,company_name:body.company_name};
  }
  return base(path,method,body,headers);
 });
 await act(async()=>root.render(<SuppliersPanel/>));await click('[data-testid="supplier-create"]');
 await input('[data-testid="supplier-company-name"]','New Supplier Ltd');await input('[data-testid="supplier-code"]','new-supplier');
 await textarea('[data-testid="supplier-reason"]','New procurement contact');await submit('[data-testid="supplier-form"]');
 expect(container.querySelector('[role="alert"]').textContent).toContain('Connection interrupted');
 await submit('[data-testid="supplier-form"]');
 const writes=api.mock.calls.filter(([,method])=>method==='POST');
 expect(writes).toHaveLength(2);expect(writes[0][3]).toEqual(writes[1][3]);
 expect(writes[1][2]).toMatchObject({company_name:'New Supplier Ltd',code:'new-supplier',contact_email:null,lead_time_days:null});
 expect(writes[1][2]).not.toHaveProperty('organization_id');
});

test('read-only users see Greek supplier details without edit actions or cost inputs',async()=>{
 mockPermissions=['shop.suppliers.view'];mockLanguage='el';
 await act(async()=>root.render(<SuppliersPanel/>));
 expect(container.textContent).toContain('Προμηθευτές');
 expect(container.querySelector('[data-testid="supplier-create"]')).toBeNull();
 expect(container.querySelector('[data-testid="supplier-edit-org1"]')).toBeNull();
 await click('[data-testid="supplier-products-org1"]');
 expect(container.querySelector('[data-testid="supplier-link-create"]')).toBeNull();
 expect(container.querySelector('[data-testid="supplier-link-edit-link1"]')).toBeNull();
});
