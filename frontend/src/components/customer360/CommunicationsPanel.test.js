import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../../api';
import {CommunicationsTimeline,CommunicationsPanel} from './CommunicationsPanel';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=>require('react').createElement('a',{...props,href:to},children)}));
jest.mock('../Elements',()=>({
 Button:({children,variant,...props})=>require('react').createElement('button',props,children),
 DateText:({value})=>require('react').createElement('span',null,value),
}));
jest.mock('../InlineError',()=>({InlineError:({error})=>error?<div role="alert">{error.message}</div>:null}));
jest.mock('./LinkedPanel',()=>({LinkedPanel:()=>null}));
jest.mock('./ReviewAndAlerts',()=>({ExpiryAlerts:()=>null}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const row=(id,channel='portal')=>({id,channel,thread_type:channel==='portal'?'conversation':'ticket',
 thread_id:'thread/1',subject:'Diagnostic question',author_name:'Workshop',body:'<script>alert(1)</script>',occurred_at:'2026-10-25T10:00:00+00:00'});
let container,root;
beforeEach(()=>{api.mockReset();container=document.createElement('div');root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());});

test('renders text safely and links each interaction to the correct portal thread',async()=>{
 api.mockResolvedValue({items:[row('email:1','email'),row('portal:1')],next_cursor:null});
 await act(async()=>root.render(<CommunicationsTimeline cid="customer/1" portal/>));
 expect(api).toHaveBeenCalledWith('/customers/customer%2F1/360/communications');
 expect(container.querySelector('script')).toBeNull();
 expect(container.textContent).toContain('<script>alert(1)</script>');
 expect([...container.querySelectorAll('a')].map(link=>link.getAttribute('href'))).toEqual([
  '/portal/support/thread%2F1','/portal/messages?conversation=thread%2F1',
 ]);
 expect(container.textContent).toContain('Incoming email');
});

test('keeps existing history on a paging error and retries the same cursor',async()=>{
 api.mockResolvedValueOnce({items:[row('portal:2')],next_cursor:'next+cursor'})
  .mockRejectedValueOnce(new Error('Connection lost'))
  .mockResolvedValueOnce({items:[row('portal:2'),row('email:1','email')],next_cursor:null});
 await act(async()=>root.render(<CommunicationsTimeline cid="c1"/>));
 await act(async()=>container.querySelector('[data-testid="c360-more-communications"]').click());
 expect(container.querySelector('[role="alert"]').textContent).toBe('Connection lost');
 expect(container.querySelectorAll('li')).toHaveLength(1);
 await act(async()=>container.querySelector('[data-testid="c360-more-communications"]').click());
 expect(api.mock.calls.slice(1).map(call=>call[0])).toEqual([
  '/customers/c1/360/communications?cursor=next%2Bcursor','/customers/c1/360/communications?cursor=next%2Bcursor',
 ]);
 expect(container.querySelectorAll('li')).toHaveLength(2);
 expect(container.querySelector('[role="alert"]')).toBeNull();
 expect(container.querySelector('[data-testid="c360-more-communications"]')).toBeNull();
});

test('ignores a previous customer response after switching accounts',async()=>{
 let resolveOld;
 api.mockImplementation(path=>path.includes('/old/')?new Promise(resolve=>{resolveOld=resolve;}):Promise.resolve({items:[row('portal:new')],next_cursor:null}));
 await act(async()=>root.render(<CommunicationsTimeline cid="old"/>));
 await act(async()=>root.render(<CommunicationsTimeline cid="new"/>));
 await act(async()=>resolveOld({items:[row('portal:old')],next_cursor:null}));
 expect(container.querySelector('[data-testid="c360-communication-portal:old"]')).toBeNull();
 expect(container.querySelector('[data-testid="c360-communication-portal:new"]')).not.toBeNull();
});

test('initial failure can be retried without showing a false empty result',async()=>{
 api.mockRejectedValueOnce(new Error('Unavailable')).mockResolvedValueOnce({items:[],next_cursor:null});
 await act(async()=>root.render(<CommunicationsTimeline cid="c1"/>));
 expect(container.querySelector('[data-testid="c360-communications-empty"]')).toBeNull();
 await act(async()=>container.querySelector('button').click());
 expect(container.querySelector('[data-testid="c360-communications-empty"]')).not.toBeNull();
});

test('the customer profile shows only account-linked website chats and safely renders their messages',async()=>{
 api.mockImplementation(async path=>{
  if(path.endsWith('/website-chats'))return {conversations:[{id:'website-1',subject:'Autotuner license support',created_at:'2026-11-08T11:00:00Z'}]};
  if(path.endsWith('/website-chats/website-1'))return {messages:[
   {id:'a',role:'user',body:'<script>no scripts</script>'},
   {id:'b',role:'assistant',body:'Your license renewal is available'}
  ]};
  return {items:[],next_cursor:null};
 });
 await act(async()=>root.render(<CommunicationsPanel cid="cust-1" version={0} options={{}} refresh={()=>{}}/>));
 await act(async()=>container.querySelector('[data-testid="c360-website-chat-tab"]').click());
 expect(container.querySelector('[data-testid="c360-website-chats"]')).not.toBeNull();
 await act(async()=>container.querySelector('[data-testid="c360-website-chat-website-1"]').click());
 expect(container.textContent).toContain('Your license renewal is available');
 expect(container.textContent).toContain('<script>no scripts</script>');
 expect(container.querySelector('script')).toBeNull();
 expect(api).toHaveBeenCalledWith('/customers/cust-1/360/website-chats/website-1');
});
