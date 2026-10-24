import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {PricingPanel} from './PricingPanel';
import {api} from '../../api';
import {useApp} from '../../context';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:jest.fn()}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect)=>require('react').useEffect(effect,[])}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,...props})=>ReactLib.createElement('button',props,children),Field:({label,children})=>ReactLib.createElement('label',null,label,children),Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,FormActions:()=>null,Badge:({value})=>ReactLib.createElement('span',null,value)};
});
jest.mock('../InlineError',()=>({InlineError:()=>null}));
jest.mock('../customer360/RecordForm',()=>({Fields:({prefix,specs,f,setF})=>{
 const ReactLib=jest.requireActual('react');
 return ReactLib.createElement(ReactLib.Fragment,null,...specs.map(spec=>spec.key==='scope'
  ?ReactLib.createElement('label',{key:spec.key},spec.key,ReactLib.createElement('select',{value:f.scope||'', 'data-testid':`${prefix}-${spec.key}`,onChange:e=>setF({...f,scope:e.target.value})},spec.options.map(option=>ReactLib.createElement('option',{key:option,value:option},option))))
  :ReactLib.createElement('input',{key:spec.key,'data-testid':`${prefix}-${spec.key}`,value:f[spec.key]??'',onChange:e=>setF({...f,[spec.key]:e.target.value})})));}}));
jest.mock('../customer360/FinancePanel',()=>({money:(minor,currency)=>`${currency} ${minor}`}));
jest.mock('./DirectoriesPanel',()=>({DirectoriesPanel:()=>null}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('dealer price rule selects an existing dealer organization',async()=>{
 useApp.mockReturnValue({language:'en',user:{permissions:['shop.pricing.view','shop.pricing.edit']},local:value=>value,error:jest.fn()});
 api.mockImplementation(path=>{
  if(path==='/shop/pricing/rules')return Promise.resolve([]);
  if(path==='/shop/products/select'||path==='/shop/taxonomy/categories'||path==='/shop/taxonomy/dealer-tiers'||path==='/customers')return Promise.resolve([]);
  if(path==='/shop/pricing/dealers')return Promise.resolve([{id:'dealer-1',name:'Workshop One',type:'dealer'}]);
  return Promise.resolve([]);
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<PricingPanel/>);await Promise.resolve();await Promise.resolve();});
 await act(async()=>{container.querySelector('[data-testid="shop-add-price-rule"]').click();await Promise.resolve();});
 await act(async()=>{const scope=container.querySelector('[data-testid="shop-price-rule-scope"]');scope.value='dealer';scope.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 const target=container.querySelector('[data-testid="shop-price-target"]');
 expect(target.tagName).toBe('SELECT');
 expect(target.querySelector('option[value="dealer-1"]').textContent).toContain('Workshop One');
 await act(async()=>root.unmount());
});
