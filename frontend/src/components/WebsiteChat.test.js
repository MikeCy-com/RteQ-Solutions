import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import WebsiteChat from './WebsiteChat';
import {api,publicApi} from '../api';

const mockUseApp=jest.fn();
jest.mock('../context',()=>({useApp:()=>mockUseApp()}));
jest.mock('../api',()=>({api:jest.fn(),publicApi:jest.fn()}));
jest.mock('../public-links',()=>({PublicLink:({to,children,...props})=>require('react').createElement('a',{...props,href:to},children)}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function mount(user){
 mockUseApp.mockReturnValue({language:'en',user});
 publicApi.mockImplementation(async()=>({enabled:true}));
 api.mockImplementation(async path=>{
  if(path==='/account/website-chats')return {conversations:[{id:'thread-old',subject:'Old diagnostic question',created_at:'2026-10-01T12:00:00Z'}]};
  if(path==='/account/website-chats/thread-old')return {messages:[{id:'m1',role:'user',body:'My previous chat message'}]};
  return {messages:[]};
 });
 const element=document.createElement('div');document.body.appendChild(element);
 const root=createRoot(element);
 await act(async()=>root.render(<WebsiteChat/>));
 return {element,root};
}

afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

test('signed-in visitors can browse account-backed history and start a new conversation',async()=>{
 const {element,root}=await mount({id:'account-1',name:'Customer',email:'customer@example.com'});
 await act(async()=>element.querySelector('[data-testid="chat-open"]').click());
 expect(element.querySelector('[data-testid="chat-show-history"]')).not.toBeNull();
 await act(async()=>element.querySelector('[data-testid="chat-show-history"]').click());
 expect(element.textContent).toContain('Old diagnostic question');
 await act(async()=>element.querySelector('[data-testid="chat-history-item-thread-old"]').click());
 expect(element.textContent).toContain('My previous chat message');
 await act(async()=>element.querySelector('[data-testid="chat-new-conversation"]').click());
 expect(element.querySelector('[data-testid="chat-history-panel"]')).toBeNull();
 expect(element.textContent).toContain('How can we help');
 await act(async()=>root.unmount());element.remove();
});

test('anonymous visitors have no stored session or account history',async()=>{
 sessionStorage.setItem('rteq-website-chat-session',JSON.stringify({id:'legacy',token:'guest-token'}));
 const {element,root}=await mount(null);
 expect(sessionStorage.getItem('rteq-website-chat-session')).toBeNull();
 await act(async()=>element.querySelector('[data-testid="chat-open"]').click());
 expect(element.querySelector('[data-testid="chat-show-history"]')).toBeNull();
 expect(api).not.toHaveBeenCalledWith('/account/website-chats');
 await act(async()=>root.unmount());element.remove();
});

test('signed-in customers resume their thread and can request an agent without a new conversation',async()=>{
 mockUseApp.mockReturnValue({language:'en',user:{id:'customer'}});
 publicApi.mockResolvedValue({enabled:true});
 let status='bot';
 api.mockImplementation(async(path,method,payload)=>{
  if(path==='/account/website-chats')return {conversations:[{id:'one',status}]};
  if(method==='POST'&&payload?.request_agent)status='waiting_agent';
  return {chat:{id:'one',status},messages:[{role:'user',body:'My chat',id:'m'}]};
 });
 const element=document.createElement('div'),root=createRoot(element);
 await act(async()=>root.render(<WebsiteChat inline portalMode/>));
 expect(element.textContent).toContain('My chat');
 await act(async()=>element.querySelector('[data-testid="request-live-agent"]').click());
 expect(api).toHaveBeenCalledWith('/account/website-chats/one/messages','POST',expect.objectContaining({request_agent:true}));
 expect(element.textContent).toContain('Waiting for an agent');
 expect(element.querySelector('[data-testid="request-live-agent"]')).toBeNull();
 await act(async()=>root.unmount());
});

test('selected Romanian guide remains visible during the agent handoff',async()=>{
 mockUseApp.mockReturnValue({language:'en',user:{id:'customer'}});
 publicApi.mockResolvedValue({enabled:true,guides_enabled:true});
 let status='bot';
 api.mockImplementation(async(path,method,payload)=>{
  if(path==='/account/website-chats')return {conversations:[{id:'one',status}]};
  if(method==='POST'&&payload?.request_agent)status='waiting_agent';
  return {chat:{id:'one',status},messages:[{role:'user',body:'Hello',id:'seed'}]};
 });
 const node=document.createElement('div'),root=createRoot(node);
 await act(async()=>root.render(<WebsiteChat inline portalMode/>));
 const select=node.querySelector('select[aria-label="Help language"]');
 await act(async()=>{select.value='ro';select.dispatchEvent(new Event('change',{bubbles:true}));});
 const button=node.querySelector('[data-testid="request-live-agent"]');
 expect(button.textContent).toContain('Discută cu un operator');
 await act(async()=>button.click());
 expect(api).toHaveBeenCalledWith('/account/website-chats/one/messages','POST',expect.objectContaining({guide_language:'ro',request_agent:true}));
 expect(node.textContent).toContain('Echipa va răspunde aici');
 await act(async()=>root.unmount());
});
