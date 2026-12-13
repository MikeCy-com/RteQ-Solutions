import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import OrderToolRegistration from './OrderToolRegistration';
import {api} from '../../api';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../Elements',()=>{
 const R=jest.requireActual('react');
 return {Button:props=>R.createElement('button',props),Field:({children})=>R.createElement('label',null,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const order={id:'order/1',customer_id:'buyer',payment_status:'paid',tool_registration_status:'partial',
 items:[{product_id:'reader',variant_id:'pro',quantity:2,title:'Reader',requires_tool_registration:true},
  {product_id:'bag',quantity:1,title:'Case',requires_tool_registration:false}],
 tool_registrations:[{product_id:'reader',variant_id:'pro',unit:1}]};
let root,node;
beforeEach(()=>{node=document.createElement('div');root=createRoot(node);api.mockReset();});
afterEach(()=>act(()=>root.unmount()));

test('staff can submit the remaining serial without specifying or changing the buyer',async()=>{
 const onChanged=jest.fn(),updated={tool_registration_status:'complete'};
 api.mockResolvedValue(updated);
 await act(async()=>root.render(<OrderToolRegistration order={order} onChanged={onChanged}/>));
 expect(node.querySelectorAll('option')).toHaveLength(1);
 expect(node.querySelector('option').textContent).toContain('#2');
 expect(node.querySelector('button').disabled).toBe(true);
 const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
 await act(async()=>node.querySelectorAll('input').forEach((input,i)=>{
  setter.call(input,i?' SERIAL-2 ':' Example ');
  input.dispatchEvent(new Event('input',{bubbles:true}));
 }));
 expect(node.querySelector('button').disabled).toBe(false);
 await act(async()=>{node.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));});
 expect(api).toHaveBeenCalledWith('/shop/management/orders/order%2F1/tools','POST',{
  product_id:'reader',variant_id:'pro',unit:2,brand:'Example',serial_number:'SERIAL-2'
 });
 expect(onChanged).toHaveBeenCalledWith(updated);
});

test('registration is unavailable before payment, without rights or after completion',async()=>{
 for(const patch of [{payment_status:'pending'},{tool_registrations:undefined},{tool_registration_status:'complete'}]){
  await act(async()=>root.render(<OrderToolRegistration order={{...order,...patch}} onChanged={jest.fn()}/>));
  expect(node.querySelector('form')).toBeNull();
 }
 expect(api).not.toHaveBeenCalled();
});
