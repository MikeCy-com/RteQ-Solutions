import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import StaffOperationsOverview from './StaffOperationsOverview';

jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children)};
});
jest.mock('./StaffNoteNotifications',()=>()=>null);
jest.mock('./StaffSupportNotifications',()=>()=>null);
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const user={id:'staff-1',name:'Alex Manager',roles:['admin']};
const permissions=new Set(['customer.read','support.read','file.read','message.read','remote.read',
 'licenses.read','finance.read','support.write','customer.notes.read','customer.write','customer.settings.write','shop.orders.view']);
const briefing={
 has_previous_visit:true,since:'2026-11-25T07:00:00+00:00',checked_at:'2026-11-25T10:00:00+00:00',
 support_new_open:2,files_new_open:1,revisions_new_open:1,website_unread_new:3,registrations_new_pending:2,shop_orders_new_ready:1
};
const data={
 customers:31,new_customers_count:4,pending_registrations:5,shop_orders_ready:3,
 recent_registrations:[{id:'reg-1',business_name:'New Garage',customer_type:'business',
   created_at:'2026-11-25T12:00:00Z'}],
 recent_shop_orders:[{id:'shop-1',order_no:'SHOP-114',shipping_address_verified:true,
   verified_at:'2026-11-25T11:15:00Z'}],
 website_enquiries_unread:3,
 messages:2,tickets:8,file_orders:6,remote_requests_count:2,
 support_breakdown:{new:3},appointments_today:1,
 license_expiry_counts:{'30_days':5},
 finance_exceptions:{overdue_invoices:2},
 website_enquiries:[{id:'web-1',name:'Web Visitor',subject:'Website quote',
  created_at:'2026-11-25T10:00:00Z'}],
 unread_conversations:[{id:'conv-1',subject:'Customer question',customer_name:'Garage',
  created_at:'2026-11-25T09:00:00Z'}],
 recent_tickets:[{id:'ticket-1',subject:'Diagnose ECU',ticket_no:'SUP-31',
  status:'open',created_at:'2026-11-25T08:00:00Z'}],
 recent_orders:[{id:'file-1',order_no:'FS-11',vehicle:'VW',
  status:'revision_requested',created_at:'2026-11-25T07:00:00Z'}],
 remote_requests:[{id:'remote-1',device_name:'Tool',
  created_at:'2026-11-25T06:00:00Z'}]
};
async function view(changes={},grants=permissions){
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 const props={d:data,language:'en',user,heroImage:'',updatedAt:'2026-11-25T11:00:00Z',
  stale:false,briefing,briefingUnavailable:false,
  chats:[{id:'chat-1',unread:true,status:'human',subject:'Key enquiry',
   last_message_at:'2026-11-25T09:30:00Z'}],
  chatsUnavailable:false,has:(p)=>grants.has(p),onSchedule:jest.fn(),...changes};
 await act(async()=>root.render(<StaffOperationsOverview {...props}/>));
 return{container,root};
}
async function close(v){await act(async()=>v.root.unmount());v.container.remove();}

test('greeting dot is not an orange span and Support is not a banner button',async()=>{
 const v=await view();
 const greeting=v.container.querySelector('[data-testid="dashboard-greeting"]');
 expect(greeting.textContent).toBe('Welcome back, Alex.');
 expect(greeting.querySelector('span')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-support-cta"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-quick-support"]')).not.toBeNull();
 await close(v);
});

test('dashboard has clear real operational counts, recent website requests, and direct links',async()=>{
 const v=await view();
 const get=(key)=>v.container.querySelector(`[data-testid="dashboard-attention-${key}"]`);
 expect(get('website').textContent).toContain('3');
 expect(get('live').textContent).toContain('1');
 expect(get('messages').textContent).toContain('2');
 expect(get('support').textContent).toContain('8');
 expect(get('files').textContent).toContain('6');
 expect(get('remote').textContent).toContain('2');
 expect(v.container.querySelector('[data-testid="dashboard-recent-website-web-1"]')
  .getAttribute('href')).toBe('/workspace/messages?tab=website&enquiry=web-1');
 expect(v.container.querySelector('[data-testid="dashboard-recent-chat-chat-1"]')
  .getAttribute('href')).toBe('/workspace/messages?tab=live&chat=chat-1');
 expect(v.container.querySelector('[data-testid="dashboard-recent-file-file-1"]')
  .getAttribute('href')).toBe('/workspace/files/file-1');
 expect(v.container.querySelector('[data-testid="dashboard-pulse-expiring"]').textContent).toContain('5');
 await close(v);
});

test('since-last-visit figures remain distinct from total open work',async()=>{
 const v=await view();
 expect(v.container.querySelector('[data-testid="dashboard-away-support"]').textContent).toContain('2');
 expect(v.container.querySelector('[data-testid="dashboard-away-files"]').textContent).toContain('1');
 expect(v.container.querySelector('[data-testid="dashboard-away-revisions"]').textContent).toContain('1');
 expect(v.container.querySelector('[data-testid="dashboard-away-website"]').textContent).toContain('3');
 expect(v.container.querySelector('[data-testid="dashboard-attention-support"]').textContent).toContain('8');
 await close(v);
});

test('first visit does not invent historical numbers',async()=>{
 const v=await view({briefing:{
  has_previous_visit:false,since:null,checked_at:'2026-11-25T11:00:00Z',
  support_new_open:null,files_new_open:null,revisions_new_open:null,website_unread_new:null
 }});
 expect(v.container.querySelector('[data-testid="dashboard-away-first"]').textContent)
  .toContain('Visit tracking starts today');
 expect(v.container.querySelector('[data-testid="dashboard-away-support"]')).toBeNull();
 await close(v);
});

test('unauthorized sections and counts are not rendered',async()=>{
 const v=await view({},new Set(['customer.read','file.read']));
 expect(v.container.querySelector('[data-testid="dashboard-attention-support"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-attention-website"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-attention-live"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-quick-messages"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-attention-files"]')).not.toBeNull();
 expect(v.container.textContent).not.toContain('Website quote');
 await close(v);
});

test('unavailable website chat feed is not presented as zero',async()=>{
 const v=await view({chatsUnavailable:true});
 const tile=v.container.querySelector('[data-testid="dashboard-attention-live"]');
 expect(tile.textContent).toContain('—');
 expect(tile.textContent).not.toContain('0');
 expect(v.container.querySelector('[data-testid="dashboard-chats-unavailable"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-recent-chat-chat-1"]')).toBeNull();
 await close(v);
});

test('dashboard outages show a stale warning and never pretend no work exists',async()=>{
 const v=await view({stale:true,briefingUnavailable:true});
 expect(v.container.querySelector('[data-testid="dashboard-stale"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-away-unavailable"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-away-support"]')).toBeNull();
 await close(v);
});


test('reopened file with recent activity rises to the top even when original order is old',async()=>{
 const v=await view({d:{...data,recent_orders:[{
  id:'file-reopened',order_no:'FS-OLD',vehicle:'BMW',
  status:'revision_requested',created_at:'2026-10-01T08:00:00Z',
  submitted_at:'2026-10-01T09:00:00Z',updated_at:'2026-11-25T13:00:00Z'
 }]}});
 const first=v.container.querySelector('[data-testid="dashboard-priority-feed"] .staff-overview-feed-list>a');
 expect(first.getAttribute('data-testid')).toBe('dashboard-recent-file-file-reopened');
 expect(first.getAttribute('href')).toBe('/workspace/files/file-reopened');
 await close(v);
});


test('pending registrations and verified paid shop orders are prominent and open exact records',async()=>{
 const v=await view();
 expect(v.container.querySelector('[data-testid="dashboard-attention-registration"]').textContent)
  .toContain('5');
 expect(v.container.querySelector('[data-testid="dashboard-attention-shop"]').textContent)
  .toContain('3');
 expect(v.container.querySelector('[data-testid="dashboard-away-registration"]').textContent)
  .toContain('2');
 expect(v.container.querySelector('[data-testid="dashboard-away-shop"]').textContent)
  .toContain('1');
 const reg=v.container.querySelector('[data-testid="dashboard-recent-registration-reg-1"]');
 const shop=v.container.querySelector('[data-testid="dashboard-recent-shop-shop-1"]');
 expect(reg.getAttribute('href')).toBe('/workspace/registrations/reg-1');
 expect(shop.getAttribute('href')).toBe('/workspace/shop/orders?order=shop-1');
 expect(v.container.querySelector('[data-testid="dashboard-quick-registrations"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-quick-shop-orders"]')).not.toBeNull();
 await close(v);
});

test('registration approval opens the canonical request without exposing a match decision',async()=>{
 const v=await view({d:{...data,pending_registrations:6,recent_registrations:[{
  id:'request-1',name:'Applicant Garage',account_type:'business',created_at:'2026-11-25T15:00:00Z'
 }]}});
 const card=v.container.querySelector('[data-testid="dashboard-attention-registration"]');
 expect(card.textContent).toContain('6');
 const row=v.container.querySelector('[data-testid="dashboard-recent-registration-request-1"]');
 expect(row.getAttribute('href')).toBe('/workspace/registrations/request-1');
 expect(row.textContent).toContain('Approval required');
 await close(v);
});
test('unprivileged technician sees neither registration identity nor paid shop order',async()=>{
 const v=await view({user:{id:'tech-1',name:'Technician',roles:['technician']}},new Set([
  'customer.read','file.read','support.read'
 ]));
 expect(v.container.querySelector('[data-testid="dashboard-attention-registration"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-attention-shop"]')).toBeNull();
 expect(v.container.textContent).not.toContain('New Garage');
 expect(v.container.textContent).not.toContain('SHOP-114');
 await close(v);
});

test('governance and infrastructure diagnostics are not embedded in Operations Center',async()=>{
 const elevated={user:{...user,roles:['super_admin']}};
 const granted=new Set([...permissions,'operations.alerts.read']);
 for(const [changes,rights] of [[{},granted],[elevated,permissions],[elevated,granted]]){
  const v=await view(changes,rights);
  expect(v.container.querySelector('[data-testid="super-admin-overview"]')).toBeNull();
  expect(v.container.textContent).not.toContain('Business and quality checks');
  expect(v.container.textContent).not.toContain('System health');
  await close(v);
 }
});
