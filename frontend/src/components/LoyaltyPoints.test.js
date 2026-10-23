import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import LoyaltyPoints from './LoyaltyPoints';
import {api} from '../api';
import {useApp} from '../context';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,variant,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Empty:({title,detail})=>ReactLib.createElement('div',null,title,detail),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,
   ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),
   ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Modal:({open,children,title})=>open?ReactLib.createElement('section',{'aria-label':title},children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const summary={customer_id:'customer-1',points_balance:85,ledger_reconciled:true,program_state:'rules_not_configured',
 earning_enabled:false,redemption_enabled:false,currency_conversion:null,entries:[{
  id:'entry-1',type:'adjustment_credit',points_delta:85,customer_note:'Goodwill points adjustment',created_at:'2026-10-23T10:00:00Z',
}]};

async function render(staffView=false,permissions=[],response=summary){
 useApp.mockReturnValue({error:jest.fn(),language:'en',user:{permissions}});
 api.mockResolvedValue(response);
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<LoyaltyPoints customerId="customer-1" staffView={staffView}/>);await Promise.resolve();});
 return {container,root};
}

test('shows customer points as a separate non-currency balance with history',async()=>{
 const{container,root}=await render();
 expect(container.querySelector('[data-testid="loyalty-points-balance"]').textContent).toBe('85');
 expect(container.textContent).toContain('no currency conversion');
 expect(container.querySelector('[data-testid="loyalty-entry-entry-1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="loyalty-adjust-open"]')).toBeNull();
 await act(async()=>root.unmount());
});

test('authorized staff can submit a reasoned and idempotent manual points adjustment',async()=>{
 api.mockResolvedValueOnce(summary).mockResolvedValueOnce({ok:true,points_balance:110})
  .mockResolvedValueOnce({...summary,points_balance:110});
 const{container,root}=await render(true,['tuning.points.manage']);
 const open=container.querySelector('[data-testid="loyalty-adjust-open"]');
 await act(async()=>open.dispatchEvent(new MouseEvent('click',{bubbles:true})));
 const setValue=(selector,value)=>{
  const input=container.querySelector(selector);
  const setter=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input),'value').set;
  setter.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));
 };
 await act(async()=>{
  setValue('[data-testid="loyalty-adjust-points"]','25');
  setValue('[data-testid="loyalty-adjust-reason"]','Approved goodwill correction');
  setValue('[data-testid="loyalty-adjust-customer-note"]','Goodwill points adjustment');
 });
 const form=container.querySelector('form');
 await act(async()=>{form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/loyalty/customer-1/adjustments','POST',{
  direction:'credit',points:25,reason:'Approved goodwill correction',customer_note:'Goodwill points adjustment',
 },expect.objectContaining({'Idempotency-Key':expect.any(String)}));
 await act(async()=>root.unmount());
});

test('hides manual adjustment while the ledger needs reconciliation',async()=>{
 const{container,root}=await render(true,['tuning.points.manage'],{...summary,ledger_reconciled:false,points_balance:null});
 expect(container.querySelector('[data-testid="loyalty-reconciliation-warning"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="loyalty-adjust-open"]')).toBeNull();
 await act(async()=>root.unmount());
});

test('explains that configured loyalty rules are still gated from automatic posting',async()=>{
 const{container,root}=await render(false,[],{...summary,program_state:'configured_but_posting_gated'});
 expect(container.textContent).toContain('Rules are saved. Earning stays disabled');
 await act(async()=>root.unmount());
});
