import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import PortalNotificationBell from './PortalNotificationBell';

let mockLanguage="en";
const mockNavigate=jest.fn();
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>({useNavigate:()=>mockNavigate}));
jest.mock('../context',()=>({useApp:()=>({language:mockLanguage,user:{id:'portal-user'}})}));
jest.mock('sonner',()=>({toast:{error:jest.fn()}}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

afterEach(()=>{mockLanguage='en';jest.resetAllMocks();document.body.innerHTML='';});

test('customer/dealer bell reads only portal-scoped records and marks them read',async()=>{
 const notice={id:'notice-1',kind:'support_ticket_reply',customer_id:'owned-customer',
  ticket_id:'ticket-1',ticket_no:'RT-1',read_by:[],created_at:'2026-11-24T09:00:00+00:00'};
 api.mockImplementation((path,method)=>{
  if(path==='/portal/notifications')return Promise.resolve([notice]);
  if(path==='/customers/owned-customer/360/notifications/notice-1/read'&&method==='POST')
   return Promise.resolve({ok:true});
  return Promise.reject(new Error('Unexpected '+path));
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>{root.render(<PortalNotificationBell/>);await Promise.resolve();});
 await act(async()=>node.querySelector('[data-testid="portal-notification-bell"]').click());
 expect(node.textContent).toContain('RT-1');
 await act(async()=>{
  node.querySelector('[data-testid="portal-notification-notice-1"]').click();
  await Promise.resolve();
 });
 expect(api).toHaveBeenCalledWith('/customers/owned-customer/360/notifications/notice-1/read','POST');
 expect(mockNavigate).toHaveBeenCalledWith('/portal/support/ticket-1');
 await act(async()=>root.unmount());
});

test('bulk mark-read uses the portal-only server-scoped endpoint',async()=>{
 api.mockImplementation((path,method)=>{
  if(path==='/portal/notifications')return Promise.resolve([
   {id:'order-notice',customer_id:'customer-1',order_id:'order-1',
    kind:'shop_shipment_update',read_by:[]},
  ]);
  if(path==='/portal/notifications/read-all'&&method==='POST')
   return Promise.resolve({ok:true,marked:1});
  return Promise.reject(new Error('Unexpected '+path));
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>{root.render(<PortalNotificationBell/>);await Promise.resolve();});
 await act(async()=>node.querySelector('[data-testid="portal-notification-bell"]').click());
 await act(async()=>{
  node.querySelector('[data-testid="portal-notifications-read-all"]').click();
  await Promise.resolve();
 });
 expect(api).toHaveBeenCalledWith('/portal/notifications/read-all','POST');
 expect(node.querySelector('[data-testid="portal-notifications-read-all"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});

test('an expiry notice takes the user to the correct account and licence tab',async()=>{
 api.mockImplementation(async path=>path==='/portal/notifications'?
  [{id:'renew',customer_id:'second',kind:'license_expiry',license_domain:'subscriptions',title:'Renew',read_by:[]}]:{ok:true});
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>root.render(<PortalNotificationBell/>));
 await act(async()=>node.querySelector('[data-testid="portal-notification-bell"]').click());
 await act(async()=>node.querySelector('[data-testid="portal-notification-renew"]').click());
 expect(mockNavigate).toHaveBeenCalledWith('/portal/tools',{state:{deviceAccount:'second',deviceTab:'subscriptions'}});
 await act(async()=>root.unmount());
});

test('Greek customers can reach notices beyond the first 25',async()=>{
 mockLanguage='el';
 api.mockResolvedValue(Array.from({length:26},(_,i)=>({id:String(i),customer_id:'first',kind:'license_expiry',
  title:'Reader',days_remaining:7,read_by:[]})));
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>root.render(<PortalNotificationBell/>));
 await act(async()=>node.querySelector('[data-testid="portal-notification-bell"]').click());
 expect(node.textContent).toContain('Λήξη άδειας');
 expect(node.querySelector('[data-testid="portal-notification-25"]')).toBeNull();
 await act(async()=>node.querySelector('[data-testid="more-notices"]').click());
 expect(node.querySelector('[data-testid="portal-notification-25"]')).toBeTruthy();
 expect(node.querySelector('[data-testid="more-notices"]')).toBeNull();
 await act(async()=>root.unmount());
});


test('abandoned cart reminders show a translated label and open the existing Shop cart',async()=>{
 api.mockImplementation((path,method)=>{
  if(path==='/portal/notifications')return Promise.resolve([
   {id:'cart-reminder',kind:'abandoned_cart',customer_id:'customer-1',
    title:'Your RTEQ Shop cart is waiting',cart_item_count:2,read_by:[]},
  ]);
  if(path==='/customers/customer-1/360/notifications/cart-reminder/read'&&method==='POST')
   return Promise.resolve({ok:true});
  return Promise.reject(new Error('Unexpected '+path));
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>{root.render(<PortalNotificationBell/>);await Promise.resolve();});
 await act(async()=>node.querySelector('[data-testid="portal-notification-bell"]').click());
 expect(node.textContent).toContain('Your shopping cart is waiting');
 expect(node.textContent).toContain('2 items');
 await act(async()=>{
  node.querySelector('[data-testid="portal-notification-cart-reminder"]').click();
  await Promise.resolve();
 });
 expect(mockNavigate).toHaveBeenCalledWith('/portal/shop/cart');
 await act(async()=>root.unmount());
});
