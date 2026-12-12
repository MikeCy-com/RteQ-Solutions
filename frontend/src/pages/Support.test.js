import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,uploadFile} from '../api';
import Support from './Support';

const mockNavigate=jest.fn();
let mockRoutePath='/workspace/support';
jest.mock('../api',()=>({api:jest.fn(),uploadFile:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({t:key=>key,error:jest.fn(),language:'en',user:{id:'support-1',roles:mockRoutePath.startsWith('/portal')?['customer']:['admin'],permissions:mockRoutePath.startsWith('/portal')?['self.read','self.write']:['support.read','support.write','support.assign']}})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {useNavigate:()=>mockNavigate,Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),useLocation:()=>({pathname:mockRoutePath})};
});
jest.mock('../components/SupportRoutingRules',()=>()=>null);
jest.mock('../components/SupportSLAPolicy',()=>()=>null);
jest.mock('../components/SupportSLAReport',()=>()=>null);
jest.mock('../components/SupportTicketNotifications',()=>()=>null);
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Empty:()=>ReactLib.createElement('div',null,'empty'),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Modal:({open,children})=>open?ReactLib.createElement('div',null,children):null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
  PageHeading:({title,action})=>ReactLib.createElement('header',null,title,action),
  SearchInput:()=>null,
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('staff sees the incoming support queue without a create-request action',async()=>{
 mockRoutePath='/workspace/support';
 api.mockImplementation(path=>path==='/support/tickets'?Promise.resolve([
  {id:'ticket-1',ticket_no:'RT-00000001',subject:'Customer request',customer_name:'Example garage',priority:'normal',status:'open',created_at:'2026-10-24T08:00:00Z'},
 ]):Promise.reject(new Error('Unexpected request: '+path)));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<Support/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="open-ticket-ticket-1"]')?.textContent).toBe('Customer request');
 expect(container.querySelector('[data-testid="new-ticket-button"]')).toBeNull();
 expect(api).not.toHaveBeenCalledWith('/customers');
 await act(async()=>root.unmount());
});

test('customer portal can start a support request and load only its own ticket options',async()=>{
 mockRoutePath='/portal/support';
 api.mockImplementation(path=>path==='/support/tickets'?Promise.resolve([]):path==='/support/request-accounts'?Promise.resolve([{id:'c'}]):path.startsWith('/support/tool-coverage?')?Promise.resolve({state:path.endsWith('t2')?'expired':'active',ends_at:'2030-01-01'}):path==='/support/ticket-options?customer_id=c'?Promise.resolve({
  vehicles:[{id:'vehicle-1',year:2022,make:'BMW',model:'M3',engine:'S58'}],
  tools:[{id:'tool-1',name:'Bench tool',brand:'RTEQ',sku:'RT-01'},{id:'t2',name:'Old tool'}],
 }):Promise.reject(new Error('Unexpected request: '+path)));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<Support/>);await Promise.resolve();await Promise.resolve();});
 await act(async()=>{container.querySelector('[data-testid="new-ticket-button"]').click();await Promise.resolve();await Promise.resolve();});
 expect(mockNavigate).toHaveBeenCalledWith('/portal/support/new');
 mockRoutePath='/portal/support/new';
 await act(async()=>root.render(<Support/>));
 expect(api).toHaveBeenCalledWith('/support/ticket-options?customer_id=c');
 const select=container.querySelector('[data-testid="ticket-tool"]');
 const choose=async value=>act(async()=>{select.value=value;select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(container.querySelector('form')).toBeNull();
 await choose('t2');
 expect(container.textContent).toContain('expired');
 expect(container.querySelector('form')).toBeNull();
 await choose('tool-1');
 expect(api).toHaveBeenCalledWith('/support/tool-coverage?customer_id=c&tool_id=tool-1');
 expect(container.querySelector('[data-testid="ticket-attachments-input"]')?.getAttribute('accept')).toContain('.pdf');
 expect(container.querySelector('[data-testid="ticket-vehicle"] option[value="vehicle-1"]')?.textContent).toContain('BMW M3');
 expect(container.querySelector('[data-testid="ticket-tool"] option[value="tool-1"]')?.textContent).toContain('Bench tool');
 await act(async()=>root.unmount());
});


test('retrying failed attachments never creates a duplicate support ticket',async()=>{
 mockRoutePath='/portal/support/new';
 Object.defineProperty(globalThis,'crypto',{configurable:true,value:{randomUUID:()=> 'example-request-id'}});
 api.mockClear();
 uploadFile.mockReset();
 api.mockImplementation((path,method)=>path==='/support/tickets'&&method==='POST'
  ?Promise.resolve({id:'ticket-created'})
  :path==='/support/tickets'?Promise.resolve([])
  :path==='/support/request-accounts'?Promise.resolve([{id:'c'}])
  :path==='/support/ticket-options?customer_id=c'?Promise.resolve({vehicles:[],tools:[{id:'one',name:'Device'}]})
  :path.startsWith('/support/tool-coverage?')?Promise.resolve({state:'active',ends_at:'2030-01-01'})
  :Promise.reject(new Error('Unexpected request: '+path)));
 uploadFile.mockRejectedValueOnce(new Error('Storage unavailable'))
  .mockResolvedValueOnce({id:'attached'});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<Support/>);await Promise.resolve();});
 await act(async()=>{const tool=container.querySelector('[data-testid="ticket-tool"]');tool.value='one';tool.dispatchEvent(new Event('change',{bubbles:true}));});
 const file=new File(['example'],'diagnostics.pdf',{type:'application/pdf'});
 const chooser=container.querySelector('[data-testid="ticket-attachments-input"]');
 await act(async()=>{
  Object.defineProperty(chooser,'files',{configurable:true,value:[file]});
  chooser.dispatchEvent(new Event('change',{bubbles:true}));
 });
 const submit=async()=>{
  await act(async()=>{
   container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
   await Promise.resolve();await Promise.resolve();await Promise.resolve();
  });
 };
 await submit();
 expect(container.querySelector('[data-testid="support-ticket-created-note"]')).not.toBeNull();
 expect(container.querySelector('a[href="/portal/support/ticket-created"]')).not.toBeNull();
 expect(uploadFile).toHaveBeenCalledTimes(1);
 await submit();
 expect(uploadFile).toHaveBeenCalledTimes(2);
 expect(api.mock.calls.filter(([path,method])=>path==='/support/tickets'&&method==='POST')).toHaveLength(1);
 expect(container.querySelector('[data-testid="support-ticket-created-note"]')).toBeNull();
 await act(async()=>root.unmount());
});
