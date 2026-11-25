import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CustomerInvitationPage from './CustomerInvitationPage';
import {publicApi} from '../api';

jest.mock('react-router-dom',()=>({Link:({to,children})=><a href={to}>{children}</a>}));
jest.mock('../api',()=>({publicApi:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',config:{brand:{name:'RTEQ'}}})}));
jest.mock('../components/Layouts',()=>({LanguageSwitch:()=>null}));
jest.mock('../browser-session',()=>({secureBrowserSessionAvailable:()=>true}));
jest.mock('../components/Elements',()=>({
 Button:({children,...props})=><button {...props}>{children}</button>,
 Field:({label,children})=><label>{label}{children}</label>,
}));
jest.mock('../components/InlineError',()=>({InlineError:({error})=>error?<p role="alert">{String(error.message||error)}</p>:null}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function render(link='/customer-invitation#token='+('x'.repeat(48))){
 window.history.replaceState(null,'',link);
 const el=document.createElement('div');document.body.append(el);
 const root=createRoot(el);
 await act(async()=>root.render(<CustomerInvitationPage/>));
 return{el,root};
}
function type(input,value){
 const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
 setter.call(input,value);
 input.dispatchEvent(new Event('input',{bubbles:true}));
}
afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

test('reads the token from the fragment and clears it from the visible URL',async()=>{
 const {el,root}=await render();
 expect(window.location.hash).toBe('');
 expect(el.querySelector('[data-testid="customer-invite-activate"]').disabled).toBe(false);
 expect(publicApi).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});

test('missing invitation token cannot submit a customer-link request',async()=>{
 const {el,root}=await render('/customer-invitation');
 expect(el.querySelector('[data-testid="customer-invite-activate"]').disabled).toBe(true);
 expect(el.textContent).toMatch(/token is missing/i);
 await act(async()=>root.unmount());
});

test('creates login without selecting or creating another customer record',async()=>{
 publicApi.mockResolvedValue({ok:true,next:'/login'});
 const{el,root}=await render();
 await act(async()=>{type(el.querySelector('[data-testid="customer-invite-email"]'),'new@example.com');});
 await act(async()=>{type(el.querySelector('[data-testid="customer-invite-name"]'),'Alex Customer');});
 await act(async()=>{type(el.querySelector('[data-testid="customer-invite-password"]'),'new secure password for me');});
 await act(async()=>{type(el.querySelector('[data-testid="customer-invite-confirm"]'),'new secure password for me');});
 await act(async()=>{el.querySelector('[data-testid="customer-invitation-form"]').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await Promise.resolve();});
 expect(publicApi).toHaveBeenCalledWith('/auth/customer-invitations/accept','POST',expect.objectContaining({
  email:'new@example.com',name:'Alex Customer',existing_account:false
 }));
 expect(el.textContent).toMatch(/account access activated/i);
 await act(async()=>root.unmount());
});
