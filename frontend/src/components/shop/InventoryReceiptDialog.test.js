import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import InventoryReceiptDialog from './InventoryReceiptDialog';
import {InventoryPanel} from './InventoryPanel';
import {api} from '../../api';

let mockPermissions,mockLanguage;
jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:mockLanguage,config:{labels:{}},user:{permissions:mockPermissions},error:jest.fn()})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>({useSearchParams:()=>{const React=require('react');const[params,setParams]=React.useState(()=>new URLSearchParams());return[params,setParams];}}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../Elements',()=>({
 Button:({children,variant,...props})=><button {...props}>{children}</button>,
 Field:({label,children})=><label>{label}{children}</label>,
 Modal:({open,children})=>open?<div role="dialog">{children}</div>:null,
}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const row={stock_key:'p1:variant:v1',product_id:'p1',variant_id:'v1',name:'Diagnostic Tool',sku:'RTEQ-PRO',on_hand:5,available:5,reserved:0,revision:3,status:'in_stock'};
const supplier={id:'link1',supplier_id:'org1',company_name:'Supplier One',supplier_code:'vendor-1',supplier_sku:'SUP-123',supplier_product_revision:7,supplier_revision:3};
let container,root,onSaved,onClose;
beforeEach(()=>{
 mockPermissions=['shop.inventory.view','shop.inventory.adjust','shop.suppliers.view'];mockLanguage='en';onSaved=jest.fn();onClose=jest.fn();
 Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn(()=> 'receipt-request-stable-001')}});
 api.mockReset().mockImplementation(async(path,method='GET')=>{
  if(path.startsWith('/shop/management/inventory/supplier-options?'))return {items:[supplier],total:1};
  if(path.startsWith('/shop/management/inventory?'))return {items:[row],total_items:1,page_size:25,location:{id:'main',name:'Main shop'}};
  if(path==='/shop/management/inventory/locations')return [{id:'main',name:'Main shop',status:'active'}];
  if(path.startsWith('/shop/management/inventory/movements?'))return [{id:'move1',quantity_delta:2,quantity_before:3,quantity_after:5,reason:'Delivery arrived',created_at:'2026-10-26T10:00:00Z',supplier_snapshot:{company_name:'Historical Supplier',supplier_code:'old-code',supplier_sku:'OLD-SKU'}}];
  if(method==='POST')return {id:'receipt1'};
  throw new Error('Unexpected test request '+path);
 });
 container=document.createElement('div');root=createRoot(container);
});
afterEach(async()=>{await act(async()=>root.unmount());});
const render=()=>act(async()=>root.render(<InventoryReceiptDialog row={row} locationId="main" locationName="Main shop" onClose={onClose} onSaved={onSaved}/>));
const click=selector=>act(async()=>container.querySelector(selector).click());
const input=(selector,value)=>act(async()=>{const node=container.querySelector(selector);Object.getOwnPropertyDescriptor(node.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(node,value);node.dispatchEvent(new Event('input',{bubbles:true}));});
const choose=value=>act(async()=>{const node=container.querySelector('[data-testid="shop-stock-receipt-supplier"]');node.value=value;node.dispatchEvent(new Event('change',{bubbles:true}));});
const submit=()=>act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));

test('supplier selection is explicit and sends the exact item and profile revisions',async()=>{
 await render();
 const query=new URL(api.mock.calls[0][0],'https://test.invalid');
 expect(query.searchParams.get('product_id')).toBe('p1');expect(query.searchParams.get('variant_id')).toBe('v1');
 expect(container.querySelector('[data-testid="shop-stock-receipt-supplier"]').value).toBe('');
 await choose('link1');await input('[data-testid="shop-stock-receipt-quantity"]','2');
 await input('[data-testid="shop-stock-receipt-reference"]','DEL-200');await input('[data-testid="shop-stock-receipt-reason"]','Actual delivery received');await submit();
 const call=api.mock.calls.find(([,method])=>method==='POST');
 expect(call[2]).toEqual({product_id:'p1',variant_id:'v1',location_id:'main',quantity:2,revision:3,reference:'DEL-200',reason:'Actual delivery received',supplier_product_id:'link1',supplier_product_revision:7,supplier_revision:3});
 expect(call[3]).toEqual({'Idempotency-Key':'receipt-request-stable-001'});
 expect(onSaved).toHaveBeenCalledTimes(1);
});

test('a lost response can be retried with the same request key and payload',async()=>{
 const base=api.getMockImplementation();let attempts=0;
 api.mockImplementation(async(path,method,...args)=>{if(method==='POST'&&++attempts===1)throw new Error('Response lost');return base(path,method,...args);});
 await render();await input('[data-testid="shop-stock-receipt-reason"]','Supplier delivery received');
 await submit();expect(container.querySelector('[role="alert"]').textContent).toContain('Response lost');await submit();
 const writes=api.mock.calls.filter(([,method])=>method==='POST');
 expect(writes).toHaveLength(2);expect(writes[1][2]).toEqual(writes[0][2]);expect(writes[1][3]).toEqual(writes[0][3]);
 expect(onSaved).toHaveBeenCalledTimes(1);
});

test('inventory-only staff keep manual receiving without supplier lookups or fields',async()=>{
 mockPermissions=['shop.inventory.adjust'];mockLanguage='el';
 await render();expect(api).not.toHaveBeenCalled();
 expect(container.querySelector('[data-testid="shop-stock-receipt-supplier"]')).toBeNull();
 expect(container.textContent).toContain('Ποσότητα που παραλήφθηκε');
 await input('[data-testid="shop-stock-receipt-reason"]','Manual stock delivery');await submit();
 expect(api.mock.calls[0][2]).not.toHaveProperty('supplier_product_id');
 expect(api.mock.calls[0][2]).not.toHaveProperty('supplier_revision');
});

test('selected supplier remains visible across result pages and can be explicitly cleared',async()=>{
 const second={...supplier,id:'link2',company_name:'Supplier Two'};
 const base=api.getMockImplementation();
 api.mockImplementation(async(path,...args)=>path.startsWith('/shop/management/inventory/supplier-options?')?{items:path.includes('page=2')?[second]:[supplier],total:26}:base(path,...args));
 await render();await choose('link1');
 const next=[...container.querySelectorAll('button')].find(button=>button.textContent==='Next suppliers');
 await act(async()=>next.click());
 expect(container.querySelector('[data-testid="shop-stock-receipt-supplier"]').value).toBe('link1');
 expect(container.querySelector('[data-testid="shop-stock-receipt-supplier-confirmation"]').textContent).toContain('Supplier One');
 await choose('');await input('[data-testid="shop-stock-receipt-reason"]','Manual delivery reference');await submit();
 const write=api.mock.calls.find(([,method])=>method==='POST');
 expect(write[2]).not.toHaveProperty('supplier_product_revision');
});

test('the Inventory receive action opens the integrated receipt form and refreshes counts',async()=>{
 await act(async()=>root.render(<InventoryPanel/>));
 await click('[data-testid="shop-stock-receive-p1:variant:v1"]');
 await choose('link1');await input('[data-testid="shop-stock-receipt-reason"]','Actual delivery received');await submit();
 expect(container.querySelector('[data-testid="shop-stock-receipt-form"]')).toBeNull();
 expect(api.mock.calls.filter(([path])=>path.startsWith('/shop/management/inventory?'))).toHaveLength(2);
});

test('stock history displays saved supplier details only with supplier access',async()=>{
 await act(async()=>root.render(<InventoryPanel/>));
 await click('[data-testid="shop-stock-history-p1:variant:v1"]');
 expect(container.textContent).toContain('Historical Supplier');expect(container.textContent).toContain('OLD-SKU');
 mockPermissions=['shop.inventory.view'];await act(async()=>root.render(<InventoryPanel/>));
 expect(container.textContent).not.toContain('Historical Supplier');expect(container.textContent).not.toContain('OLD-SKU');
});
