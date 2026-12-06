import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import WinolsIntegrationPanel from './WinolsIntegrationPanel';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Empty:({title})=>ReactLib.createElement('div',null,title||'empty'),
 };
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function mount(props){
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{
  root.render(<WinolsIntegrationPanel language="en" onError={jest.fn()} {...props}/>);
  await new Promise(resolve=>setTimeout(resolve,0));
 });
 return {container,root};
}
afterEach(()=>api.mockReset());

const item={id:'item1',name:{en:'ECU Stage 1'},service_id:'svc1',
 state:'working',fitment:{state:'confirmed'}};
const clean={id:'file1',sha256:'a'.repeat(64),role:'input',category:'original',
 status:'clean',is_deleted:false,created_at:'2026-11-24T10:00:00Z'};

test('disabled WinOLS bridge never offers a search and never implies file delivery',async()=>{
 api.mockImplementation(route=>Promise.resolve(route==='/winols/status'?{
  enabled:false,agent_polling:false,automatic_delivery_enabled:false
 }:[]));
 const{container,root}=await mount({orderId:'order1',items:[item],assets:[clean],canManage:true});
 const text=container.textContent;
 expect(text).toContain('Integration not enabled');
 expect(text).toContain('Automatic file delivery is disabled');
 expect(container.querySelector('[data-testid="winols-search-item1"]').disabled).toBe(true);
 await act(async()=>root.unmount());container.remove();
});

test('connected broker can queue a clean original; result is review-only',async()=>{
 api.mockImplementation((route,method)=>{
  if(route==='/winols/status')return Promise.resolve({
   enabled:true,agent_polling:true,automatic_delivery_enabled:false});
  if(route.endsWith('/matches'))return Promise.resolve([]);
  if(method==='POST'&&route.endsWith('/search'))return Promise.resolve({job:{id:'job1'}});
  return Promise.reject(Error('Unexpected API call: '+route));
 });
 const{container,root}=await mount({orderId:'order1',items:[item],assets:[clean],canManage:true});
 expect(container.textContent).toContain('Agent recently polled');
 const trigger=container.querySelector('[data-testid="winols-search-item1"]');
 expect(trigger.disabled).toBe(false);
 await act(async()=>{trigger.click();await new Promise(resolve=>setTimeout(resolve,0));});
 expect(api).toHaveBeenCalledWith('/winols/orders/order1/items/item1/search','POST');
 await act(async()=>root.unmount());container.remove();
});

test('quarantined originals block matching even while the agent is online',async()=>{
 api.mockImplementation(route=>Promise.resolve(route==='/winols/status'?{
  enabled:true,agent_polling:true
 }:[]));
 const{container,root}=await mount({orderId:'order1',items:[item],
   assets:[{...clean,status:'quarantined'}],canManage:true});
 expect(container.textContent).toContain('wait for a clean malware scan');
 expect(container.querySelector('[data-testid="winols-search-item1"]').disabled).toBe(true);
 await act(async()=>root.unmount());container.remove();
});
