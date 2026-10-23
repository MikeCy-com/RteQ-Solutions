import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import LoyaltyProgramSettings from './LoyaltyProgramSettings';
import {api} from '../api';
import {useApp} from '../context';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('./Elements',()=>{
 const R=jest.requireActual('react');
 return {
  Badge:({value})=>R.createElement('span',null,value),
  Button:({children,variant,...props})=>R.createElement('button',props,children),
  Empty:({title})=>R.createElement('div',null,title),
  Field:({label,children})=>R.createElement('label',null,label,children),
  Modal:({open,children,title})=>open?R.createElement('section',{'aria-label':title},children):null,
  Notice:({children})=>R.createElement('aside',null,children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const policy={currency:'EUR',minor_units_per_currency_unit:100,spend_basis:'after_discounts_excluding_tax',points_per_currency_unit:5,
 minimum_order_value_minor:null,maximum_points_per_order:null,eligible_order_types:['products'],eligible_service_ids:[],excluded_product_ids:[],
 availability_delay_hours:null,expiry_days:null,refund_policy:'manual_review',wallet_payment_eligible:false};
const program={id:'default',record_version:4,earning:policy,earning_effective:false,redemption_effective:false,posting_gates:['paid_order_and_refund_source_not_connected']};

async function render(){
 useApp.mockReturnValue({error:jest.fn(),language:'en'});
 api.mockImplementation((path,method)=>{
  if(path==='/loyalty/program'&&method==='PUT')return Promise.resolve({...program,record_version:5});
  if(path==='/loyalty/program')return Promise.resolve(program);
  if(path==='/loyalty/rewards'&&method==='POST')return Promise.resolve({id:'draft-1',status:'draft'});
  if(path==='/loyalty/rewards')return Promise.resolve({items:[],redemption_effective:false});
  return Promise.reject(new Error(`Unexpected request: ${path} ${method}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<LoyaltyProgramSettings/>);await Promise.resolve();await Promise.resolve();});
 return{container,root};
}
const setValue=(container,selector,value)=>{
 const input=container.querySelector(selector);const setter=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input),'value').set;
 setter.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));
};

test('shows the posting gate and preserves configured rules without activating earnings',async()=>{
 const{container,root}=await render();
 expect(container.textContent).toContain('Earning and redemption stay disabled');
 expect(container.querySelector('[data-testid="loyalty-policy-rate"]').value).toBe('5');
 await act(async()=>{container.querySelector('.loyalty-rule-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/loyalty/program','PUT',expect.objectContaining({
  expected_record_version:4,
  earning:expect.objectContaining({currency:'EUR',points_per_currency_unit:5,eligible_order_types:['products']}),
 }));
 await act(async()=>root.unmount());
});

test('creates a reward as a draft with no inferred monetary value',async()=>{
 const{container,root}=await render();
 await act(async()=>container.querySelector('[data-testid="loyalty-reward-add"]').click());
 await act(async()=>{setValue(container,'[data-testid="loyalty-reward-name-en"]','Workshop reward');setValue(container,'[data-testid="loyalty-reward-points"]','500');});
 await act(async()=>{container.querySelector('.loyalty-reward-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/loyalty/rewards','POST',expect.objectContaining({
  name_en:'Workshop reward',reward_type:'fixed_reward',points_cost:500,status:'draft',value_minor_units:null,currency:null,
 }));
 await act(async()=>root.unmount());
});

test('saves customer tier qualification settings without enabling tier evaluation',async()=>{
 const{container,root}=await render();
 await act(async()=>container.querySelector('[data-testid="loyalty-tier-add"]').click());
 await act(async()=>{
  setValue(container,'[data-testid="loyalty-tier-name-en-0"]','Bronze');
  setValue(container,'[data-testid="loyalty-tier-period"]','lifetime');
 });
 await act(async()=>{container.querySelector('.loyalty-rule-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/loyalty/program','PUT',expect.objectContaining({
  expected_record_version:4,
  tier_policy:expect.objectContaining({evaluation_period:'lifetime',tiers:[expect.objectContaining({name_en:'Bronze',qualification_spend_minor:null,points_multiplier_bps:null})]}),
 }));
 await act(async()=>root.unmount());
});
