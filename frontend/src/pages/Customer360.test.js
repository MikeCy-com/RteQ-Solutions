import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import Customer360 from './Customer360';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  useParams:()=>({id:'customer-1'}),
  useSearchParams:()=>[new URLSearchParams(globalThis.__c360TestQuery||'section=business'),globalThis.__c360SetParams||jest.fn()],
  Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),
 };
});
jest.mock('../context',()=>({useApp:()=>({language:'en',user:{permissions:globalThis.__c360Permissions||['customer.notes.write','customer.write']}})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Badge:({value})=>ReactLib.createElement('span',null,value),
  DateText:({value})=>ReactLib.createElement('span',null,value||'—'),
  Field:({children})=>ReactLib.createElement('label',null,children),
  Icon:()=>null,
 };
});
jest.mock('../components/InlineError',()=>({InlineError:()=>null}));
jest.mock('../components/CustomerOnboarding',()=>({CustomerForm:()=>null}));
jest.mock('../components/customer360/RecordForm',()=>({RecordForm:()=>null}));
jest.mock('../components/customer360/RecordsPanel',()=>({RecordsPanel:({kind,onAssign})=>{
 const ReactLib=jest.requireActual('react');
 return ReactLib.createElement('div',{'data-testid':'mock-records-'+kind},
  kind==='tools'&&onAssign?ReactLib.createElement('button',{'data-testid':'mock-manage-tool-licences',
   onClick:()=>onAssign({id:'tool-1'})},'Manage licences'):null);
}}));
jest.mock('../components/customer360/FinancePanel',()=>({FinancePanel:()=>null,money:()=>''}));
jest.mock('../components/LoyaltyPoints',()=>()=>null);
jest.mock('../components/customer360/SettingsPanels',()=>({SettingsPanel:()=>null,ConsentPanel:()=>null,DocumentsPanel:()=>null}));
jest.mock('../components/customer360/LinkedPanel',()=>({LinkedPanel:()=>null}));
jest.mock('../components/customer360/CommunicationsPanel',()=>({CommunicationsPanel:()=>null}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('removes header quick actions while keeping Notes and Business section controls',async()=>{
 api.mockImplementation(path=>path==='/customers/customer-1/360'?Promise.resolve({
  customer:{id:'customer-1',business_name:'Example Garage',status:'active',customer_type:'business',
   owner_org_id:'rteq',city:'Larnaca',country_code:'CY',email:'owner@example.test'},
  domains:['notes','business'],summary:{},completeness:80,last_activity:null,
 }):Promise.resolve({}));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<Customer360/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="c360-quick-add-note"]')).toBeNull();
 expect(container.querySelector('[data-testid="edit-customer"]')).toBeNull();
 expect(container.querySelector('[data-testid="c360-refresh"]')).toBeNull();
 expect(container.querySelector('[data-testid="c360-nav-notes"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="c360-nav-business"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="c360-edit-business"]')).not.toBeNull();
 await act(async()=>root.unmount());
});


const summary={customer:{id:'customer-1',business_name:'Example Garage',status:'active',
 customer_type:'business',owner_org_id:'rteq',city:'Larnaca',country_code:'CY',
 email:'owner@example.test'},domains:['business','tools','licenses','notes'],summary:{
 tools:1,active_updates:1,active_support:0,expiring_soon:0
 },completeness:88,last_activity:null};

async function renderCustomer360(query,perms=['customer.write','tools.read','licenses.read','licenses.write']){
 globalThis.__c360TestQuery=query;
 globalThis.__c360Permissions=perms;
 globalThis.__c360SetParams=jest.fn();
 api.mockImplementation(path=>{
  if(path==='/customers/customer-1/360')return Promise.resolve({...summary,domains:globalThis.__c360Domains||summary.domains});
  if(path==='/customers/customer-1/360/options')return Promise.resolve({
   tools:[{id:'tool-1',name:'Autotuner',serial_number:'AT-2026'}]});
  if(path==='/customers/customer-1/360/records/tools')return Promise.resolve([{id:'tool-1',name:'Autotuner',serial_number:'AT-2026'}]);
  if(path==='/customers/customer-1/360/documents'&&globalThis.__c360RejectDocuments)return Promise.reject(new Error('Document storage unavailable'));
  return Promise.resolve([]);
 });
 const container=document.createElement('div');
 document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{
  root.render(<Customer360/>);
  await new Promise(resolve=>setTimeout(resolve,0));
 });
 return {container,root};
}
async function closeCustomer360(view){
 await act(async()=>view.root.unmount());
 view.container.remove();
 globalThis.__c360TestQuery=undefined;
 globalThis.__c360Permissions=undefined;
 globalThis.__c360SetParams=undefined;
 globalThis.__c360RejectDocuments=undefined;
 globalThis.__c360Domains=undefined;
}

test('customer 360 groups 16 possible sections into task-oriented navigation with only one open group',async()=>{
 const view=await renderCustomer360('section=licenses');
 const group=view.container.querySelector('[data-testid="c360-group-customer"]');
 expect(group).not.toBeNull();
 expect(group.getAttribute('aria-expanded')).toBe('true');
 const administration=view.container.querySelector('[data-testid="c360-group-management"]');
 expect(administration.getAttribute('aria-expanded')).toBe('false');
 expect(view.container.querySelector('[data-testid="c360-nav-notes"]')).not.toBeNull();
 await act(async()=>administration.click());
 expect(administration.getAttribute('aria-expanded')).toBe('true');
 expect(group.getAttribute('aria-expanded')).toBe('false');
 await closeCustomer360(view);
});

test('licence hub displays independent update and support categories and scopes the purchased tool',async()=>{
 const view=await renderCustomer360('section=licenses&license=updates&tool=tool-1');
 expect(view.container.querySelector('[data-testid="c360-licence-hub"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-license-tab-updates"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-license-tab-support-licenses"]')).not.toBeNull();
 const selector=view.container.querySelector('[data-testid="c360-licence-tool-filter"]');
 expect(selector.value).toBe('tool-1');
 expect(view.container.textContent).toContain('Software-update access');
 expect(view.container.textContent).toContain('Independent from software updates');
 await act(async()=>view.container.querySelector('[data-testid="c360-license-tab-support-licenses"]').click());
 expect(globalThis.__c360SetParams).toHaveBeenCalledWith({
  section:'licenses',license:'support-licenses',tool:'tool-1'
 });
 await closeCustomer360(view);
});

test('tool licence action navigates to central update hub rather than opening a second editor',async()=>{
 const view=await renderCustomer360('section=tools');
 const button=view.container.querySelector('[data-testid="mock-manage-tool-licences"]');
 expect(button).not.toBeNull();
 await act(async()=>button.click());
 expect(globalThis.__c360SetParams).toHaveBeenCalledWith({
  section:'licenses',license:'updates',tool:'tool-1'
 });
 await closeCustomer360(view);
});

test('document storage outage does not block the licence hub or tool selector',async()=>{
 globalThis.__c360Domains=[...summary.domains,'documents','activity'];
 globalThis.__c360RejectDocuments=true;
 const view=await renderCustomer360('section=licenses');
 expect(view.container.querySelector('[data-testid="c360-licence-hub"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-licence-tool-filter"]').value).toBe('');
 expect(view.container.textContent).toContain('Autotuner');
 await closeCustomer360(view);
});

test('overview offers quick links to the canonical tool and licence areas',async()=>{
 const view=await renderCustomer360('section=overview');
 expect(view.container.querySelector('[data-testid="c360-overview-shortcuts"]')).not.toBeNull();
 await act(async()=>view.container.querySelector('[data-testid="c360-shortcut-licenses"]').click());
 expect(globalThis.__c360SetParams).toHaveBeenCalledWith({section:'licenses'});
 await closeCustomer360(view);
});

test('workshop access is scoped to staff with settings access',async()=>{
 let view=await renderCustomer360('section=workshop',['customer.read']);
 expect(view.container.querySelector('[data-testid="c360-nav-workshop"]')).toBeNull();
 await closeCustomer360(view);
 view=await renderCustomer360('section=workshop',['customer.read','customer.settings.write']);
 expect(view.container.querySelector('[data-testid="customer-invitations"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="crm-business-approval"]')).not.toBeNull();
 await closeCustomer360(view);
});
