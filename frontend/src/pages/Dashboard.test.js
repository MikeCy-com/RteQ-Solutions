import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Dashboard from './Dashboard';
import {api} from '../api';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
 language:'en',user:{
  id:'staff-1',name:'Alex Manager',roles:['admin'],permissions:[
   'customer.read','support.read','support.write','file.read','message.read',
   'remote.read','licenses.read','customer.notes.read'
  ],timezone:'Europe/Nicosia'
 },
 config:{brand:{hero_image:''}},
 t:(value)=>value,local:(value)=>typeof value==='object'?value.en||'':value,
 error:jest.fn()
})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  useLocation:()=>({pathname:globalThis.__dashboardPath||'/workspace',search:''}),
  Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),
 };
});
jest.mock('../components/StaffOperationsOverview',()=>{
 const ReactLib=jest.requireActual('react');
 return {__esModule:true,default:({d,stale,briefing})=>ReactLib.createElement('section',{
  'data-testid':'mock-staff-overview','data-ready':!!d,'data-stale':!!stale,
  'data-visited':!!briefing
 },'Compact operations overview')};
});
jest.mock('../components/StaffNoteNotifications',()=>()=>null);
jest.mock('../components/StaffSupportNotifications',()=>()=>null);
jest.mock('../components/FileOrderNotifications',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Stat:({label,value})=>ReactLib.createElement('div',null,label,':',value),
  Icon:()=>null,
  Badge:({value})=>ReactLib.createElement('span',null,value),
  DateText:({value})=>ReactLib.createElement('span',null,value||'—'),
  Empty:()=>null,
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Field:({children})=>ReactLib.createElement('div',null,children),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  FormActions:()=>null
 };
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const operations={
 customers:4, tickets:3,file_orders:2,messages:1,website_enquiries_unread:2,
 wallet:{available:0,reserved:0},recent_tickets:[],recent_orders:[],
 activity:[],expiring_licenses:[],license_expiry_counts:{},
 support_breakdown:{},remote_requests:[],remote_requests_count:0,
 unread_conversations:[],website_enquiries:[],finance_exceptions:{},
 technician_workload:[],new_customers:[],new_customers_count:0,
 appointments_today:0,appointments:[]
};
const briefing={
 has_previous_visit:true,since:'2026-11-25T08:00:00Z',checked_at:'2026-11-25T12:00:00Z',
 support_new_open:2,files_new_open:1,revisions_new_open:0,website_unread_new:1
};

async function flush(){await Promise.resolve();await Promise.resolve();await Promise.resolve();}
async function display(path='/workspace'){
 globalThis.__dashboardPath=path;
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{root.render(<Dashboard/>);await flush();});
 return {container,root};
}
async function close(v){await act(async()=>v.root.unmount());v.container.remove();globalThis.__dashboardPath=undefined;}

beforeEach(()=>{
 api.mockReset();
 api.mockImplementation(path=>{
  if(path==='/operations')return Promise.resolve(operations);
  if(path==='/operations/dashboard-visit')return Promise.resolve(briefing);
  if(path==='/staff/website-chats')return Promise.resolve([]);
  return Promise.resolve({});
 });
});
afterEach(()=>{jest.useRealTimers();});

test('back office uses compact overview and records a real visit exactly once after loading',async()=>{
 const v=await display();
 expect(v.container.querySelector('[data-testid="mock-staff-overview"]')).not.toBeNull();
 expect(v.container.querySelector('a[href="/workspace/marketing/shop"]')).toBeNull();
 expect(v.container.querySelector('.stats-grid')).toBeNull();
 const calls=api.mock.calls.filter(call=>call[0]==='/operations/dashboard-visit');
 expect(calls).toHaveLength(1);
 expect(calls[0][1]).toBe('POST');
 await close(v);
});

test('regular 30-second operations polling never records another away-visit checkpoint',async()=>{
 jest.useFakeTimers();
 const v=await display();
 expect(api.mock.calls.filter(call=>call[0]==='/operations/dashboard-visit')).toHaveLength(1);
 await act(async()=>{jest.advanceTimersByTime(90000);await flush();});
 expect(api.mock.calls.filter(call=>call[0]==='/operations').length).toBeGreaterThan(1);
 expect(api.mock.calls.filter(call=>call[0]==='/operations/dashboard-visit')).toHaveLength(1);
 await close(v);
});

test('portal keeps the original self-service dashboard, with no Support CTA in greeting',async()=>{
 const v=await display('/portal');
 expect(v.container.querySelector('[data-testid="mock-staff-overview"]')).toBeNull();
 expect(v.container.querySelector('.stats-grid')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-support-cta"]')).toBeNull();
 expect(v.container.querySelector('[data-testid="dashboard-greeting"]').textContent)
  .toContain('Alex.');
 expect(api.mock.calls.some(call=>call[0]==='/operations/dashboard-visit')).toBe(false);
 await close(v);
});
