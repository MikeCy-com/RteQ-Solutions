import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../../api';
import CustomerInvitePanel from './CustomerInvitePanel';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../Elements',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('../InlineError',()=>({InlineError:({error})=>error?<p role="alert">{error.message}</p>:null}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function mount(customer,contactPermissions=['customer.read'],manual=false){
 api.mockImplementation((path,method)=>{
  if(method==='POST')return Promise.resolve({ok:true,invitation_url:'https://shop.example/customer-invitation#token=test'});
  if(path.endsWith('/records/contacts'))return Promise.resolve([
   {id:'contact-1',name:'Existing Contact',email:'contact@example.com',portal_user_id:null,portal_permissions:contactPermissions}
  ]);
  if(path.endsWith('/invitations'))return Promise.resolve({invitations:[],delivery_available:!manual,manual_available:manual});
  return Promise.reject(new Error('Unexpected API call: '+path));
 });
 const host=document.createElement('div');document.body.appendChild(host);
 const root=createRoot(host);
 await act(async()=>{root.render(<CustomerInvitePanel cid="customer-1" customer={customer}/>);await Promise.resolve();});
 return {host,root};
}
afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

test('an imported customer with disabled portal cannot be invited yet',async()=>{
 const{host,root}=await mount({status:'active',customer_type:'business',portal_enabled:false,onboarding_state:'ready'});
 const select=host.querySelector('[data-testid="customer-invite-contact"]');
 await act(async()=>{select.value='contact-1';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.textContent).toMatch(/portal access is disabled/i);
 expect(host.querySelector('[data-testid="customer-invite-send"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});

test('an unclassified customer is blocked with actionable guidance',async()=>{
 const{host,root}=await mount({status:'active',customer_type:'unclassified',portal_enabled:true,onboarding_state:'ready'});
 expect(host.textContent).toMatch(/classify this customer/i);
 expect(host.querySelector('[data-testid="customer-invite-send"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});

test('an active enabled customer can queue invitation to existing contact',async()=>{
 const{host,root}=await mount({status:'active',customer_type:'business',portal_enabled:true,onboarding_state:'ready'});
 const select=host.querySelector('[data-testid="customer-invite-contact"]');
 await act(async()=>{select.value='contact-1';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('[data-testid="customer-invite-send"]').disabled).toBe(false);
 await act(async()=>{host.querySelector('[data-testid="customer-invite-send"]').click();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/customers/customer-1/360/invitations','POST',{contact_id:'contact-1'});
 await act(async()=>root.unmount());
});


test('staff is shown how to fix contacts without portal read access',async()=>{
 const{host,root}=await mount(
  {status:'active',customer_type:'business',portal_enabled:true,onboarding_state:'ready'},[]);
 const select=host.querySelector('[data-testid="customer-invite-contact"]');
 await act(async()=>{select.value='contact-1';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('[data-testid="customer-invite-contact-permission"]')).not.toBeNull();
 expect(host.textContent).toMatch(/needs Customer read permission/i);
 expect(host.querySelector('[data-testid="customer-invite-send"]').disabled).toBe(true);
 await act(async()=>root.unmount());
});

test('manual handoff requires proof and can be copied without email delivery',async()=>{
 const{host,root}=await mount({status:'active',customer_type:'business'},['customer.read'],true);
 const select=host.querySelector('select');
 await act(async()=>{select.value='contact-1';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('[data-testid="customer-invite-send"]').disabled).toBe(true);
 await act(async()=>host.querySelector('[data-testid="customer-invite-manual"]').click());
 expect(host.querySelector('input[readonly]')).toBeNull();
 host.querySelector('[name=password]').value='example';
 host.querySelector('[name=code]').value='123456';
 await act(async()=>host.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api).toHaveBeenCalledWith('/customers/customer-1/360/invitations/link','POST',{contact_id:'contact-1',current_password:'example',current_code:'123456'});
 const writeText=jest.fn().mockResolvedValue(undefined);
 Object.defineProperty(navigator,'clipboard',{value:{writeText},configurable:true});
 await act(async()=>host.querySelector('[data-testid="customer-invite-copy"]').click());
 expect(writeText).toHaveBeenCalledWith('https://shop.example/customer-invitation#token=test');
 await act(async()=>{select.value='';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('input[readonly]')).toBeNull();
 delete navigator.clipboard;
 await act(async()=>root.unmount());
});
