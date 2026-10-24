import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {PromotionsPanel} from './PromotionsPanel';
import {api} from '../../api';
import {useApp} from '../../context';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:jest.fn()}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect)=>require('react').useEffect(effect,[])}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,...props})=>ReactLib.createElement('button',props,children),Field:({label,children})=>ReactLib.createElement('label',null,label,children),Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('promotion manager sees only aggregate verified coupon use and discount totals',async()=>{
 useApp.mockReturnValue({language:'en',error:jest.fn(),local:(value)=>value});
 api.mockImplementation((path)=>{
  if(path==='/shop/promotions')return Promise.resolve([{id:'promo-1',name:'Workshop offer',code:'WORK10',discount_type:'percentage',value:1000,currency:'EUR',scope:'all',starts_at:'2026-01-01T00:00:00Z',ends_at:'2027-01-01T00:00:00Z',status:'active'}]);
  if(path.startsWith('/shop/management/promotions/performance'))return Promise.resolve({period:{start:'2026-10-01',end:'2026-10-30'},items:[{promotion_id:'promo-1',currency:'EUR',verified_order_count:3,discount_minor:1250}]});
  return Promise.resolve([]);
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<PromotionsPanel/>);await Promise.resolve();await Promise.resolve();});
 const card=container.querySelector('[data-testid="shop-promotion-performance-promo-1"]');
 expect(card.textContent).toContain('3 orders');
 expect(card.textContent).toContain('€12.50');
 expect(container.textContent).toContain('Only orders with verified payment are counted');
 expect(container.textContent).not.toContain('customer-');
 await act(async()=>root.unmount());
});
