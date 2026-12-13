import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import OrderLicencePanel from './OrderLicencePanel';
import {ActivationFilter} from './OrderProgress';
import {api} from '../../api';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',user:{permissions:[]},error:jest.fn()})}));
jest.mock('react-router-dom',()=>({Link:()=>null}));
jest.mock('../Elements',()=>{
 const R=jest.requireActual('react');
 return {Button:({variant,children,...props})=>R.createElement('button',props,children),
  Field:({children})=>R.createElement('label',null,children),Notice:({children})=>R.createElement('div',null,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
beforeEach(()=>{node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);api.mockReset();});
afterEach(()=>{act(()=>root.unmount());node.remove();});
const tick=()=>act(async()=>{await new Promise(resolve=>setTimeout(resolve,12));});
const change=async(selector,value)=>act(async()=>{
 const element=node.querySelector(selector);
 element.value=value;element.dispatchEvent(new Event('change',{bubbles:true}));
});

test('operator explicitly selects a matching renewal and changing device clears the target',async()=>{
 api.mockImplementation(async url=>{
  if(!url.includes('/options?'))return {payment_status:'paid',license_grants:[{key:'a:b',name:'Updates',requires_tool:true}]};
  if(url.includes('tool_id='))return {requires_renewal:true,renewals:[{id:'old',ends_at:'2027-03-01'}]};
  return {tools:[{id:'a/b',name:'Scanner',serial_number:'123'}]};
 });
 await act(async()=>root.render(<OrderLicencePanel order={{id:'order'}} onChanged={jest.fn()}/>));
 await act(async()=>node.querySelector('button').click());
 await tick();
 await change('[data-testid="activation-tool"]','a/b');
 await tick();
 expect(api).toHaveBeenCalledWith('/shop/management/orders/order/license-grants/options?grant_key=a%3Ab&tool_id=a%2Fb');
 const renew='[data-testid="activation-renewal"]';
 expect(node.querySelector(renew).value).toBe('');
 expect(node.querySelector(renew).required).toBe(true);
 await change(renew,'old');
 expect(node.querySelector(renew).value).toBe('old');
 await act(async()=>Array.from(node.querySelectorAll('button')).find(b=>b.textContent==='Change device').click());
 await tick();
 expect(node.querySelector(renew)).toBeNull();
 expect(node.querySelector('[data-testid="activation-tool"]').value).toBe('');
 expect(api.mock.calls.every(args=>args.length===1)).toBe(true);
});

test('activation queue can select orders marked for review',async()=>{
 const select=jest.fn();
 await act(async()=>root.render(<ActivationFilter language="en" value="" onChange={select}/>));
 await change('select','review');
 expect(select).toHaveBeenCalledWith('review');
});
