import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import Customer360 from './Customer360';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  useParams:()=>({id:'customer-1'}),
  useSearchParams:()=>[new URLSearchParams('section=business'),jest.fn()],
  Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),
 };
});
jest.mock('../context',()=>({useApp:()=>({language:'en',user:{permissions:['customer.notes.write','customer.write']}})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Badge:({value})=>ReactLib.createElement('span',null,value),
  DateText:({value})=>ReactLib.createElement('span',null,value||'—'),
  Icon:()=>null,
 };
});
jest.mock('../components/InlineError',()=>({InlineError:()=>null}));
jest.mock('../components/CustomerOnboarding',()=>({CustomerForm:()=>null}));
jest.mock('../components/customer360/RecordForm',()=>({RecordForm:()=>null}));
jest.mock('../components/customer360/RecordsPanel',()=>({RecordsPanel:()=>null}));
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
