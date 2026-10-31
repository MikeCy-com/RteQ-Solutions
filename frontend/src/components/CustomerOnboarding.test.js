import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import {CustomerForm} from './CustomerOnboarding';

jest.mock('../api',()=>({api:jest.fn(),ApiError:class extends Error{}}));
jest.mock('../context',()=>({useApp:()=>({language:'en',t:key=>key})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('sonner',()=>({toast:{success:jest.fn()}}));
jest.mock('./customer360/RecordForm',()=>({Fields:()=>null}));
jest.mock('./InlineError',()=>({InlineError:()=>null}));
jest.mock('./Elements',()=>{
 const R=jest.requireActual('react');
 return {Modal:({children})=>R.createElement('div',null,children),Field:({label,children})=>R.createElement('label',null,label,children),Button:({children,variant,...props})=>R.createElement('button',props,children)};
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
Object.defineProperty(globalThis,'crypto',{configurable:true,value:{randomUUID:()=> '12345678-1234-4123-8123-123456789012'}});
let container,root;
const initial={id:'offline-1',business_name:'Offline customer',name:'Offline customer',email:'',phone:'5550100',secondary_phone:'+12 555 0101',country_code:'',customer_type:'unclassified',status:'active'};

beforeEach(()=>{api.mockReset();api.mockImplementation(path=>Promise.resolve(path==='/crm/onboarding-options'?{countries:['CY','GR'],vies_countries:['CY']}:{}));container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();});

test('edits a phone-only imported customer without inventing email, country or customer type',async()=>{
 const onSaved=jest.fn();
 await act(async()=>{root.render(<CustomerForm open initial={initial} onSaved={onSaved} onClose={()=>{}}/>);});
 expect(container.querySelector('[data-testid="customer-secondary_phone"]').value).toBe('+12 555 0101');
 expect(container.querySelector('[data-testid="customer-country_code"]').value).toBe('');
 await act(async()=>{container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));});
 expect(api).toHaveBeenCalledWith('/customers/offline-1','PUT',expect.objectContaining({email:'',country_code:'',customer_type:'unclassified',secondary_phone:'+12 555 0101'}),{});
 expect(onSaved).toHaveBeenCalledTimes(1);
});

test('still rejects a malformed nonempty email before saving',async()=>{
 await act(async()=>{root.render(<CustomerForm open initial={{...initial,email:'bad address'}} onSaved={()=>{}} onClose={()=>{}}/>);});
 await act(async()=>{container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));});
 expect(container.querySelector('[data-testid="customer-error-email"]').textContent).toBe('customer_required_email');
 expect(api.mock.calls.some(([,method])=>method==='PUT'||method==='POST')).toBe(false);
});
