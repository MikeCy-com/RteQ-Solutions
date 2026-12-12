import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import Messages from './Messages';

let mockLocation={pathname:'/portal/messages',search:''};
jest.mock('../components/WebsiteChat',()=>({inline})=><div data-testid="unified-chat">{String(inline)}</div>);
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>({useLocation:()=>mockLocation}));
jest.mock('../context',()=>({useApp:()=>({language:'en',t:key=>key,error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../components/customer360/CommunicationsPanel',()=>({CommunicationsTimeline:({cid,portal})=><div data-testid="timeline" data-customer={cid} data-portal={String(portal)}/>}));
jest.mock('../components/Elements',()=>({
 PageHeading:({action})=><div>{action}</div>,Button:({children,...props})=><button {...props}>{children}</button>,
 Field:({children})=><div>{children}</div>,Modal:()=>null,FormActions:()=>null,Empty:()=>null,
 DateText:()=>null,Badge:()=>null,
 Tabs:({items,onChange})=><nav>{items.map(item=><button key={item.id} data-tab={item.id} onClick={()=>onChange(item.id)}>{item.label}</button>)}</nav>,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let container,root;
beforeEach(()=>{
 mockLocation={pathname:'/portal/messages',search:''};
 api.mockReset().mockImplementation(path=>{
  if(path==='/conversations/accounts')return Promise.resolve([{id:'c1',business_name:'Workshop One'},{id:'c2',business_name:'Workshop Two'}]);
  if(path==='/conversations')return Promise.resolve([{id:'conv1',subject:'Portal question',customer_name:'Workshop One'}]);
  if(path==='/conversations/conv1')return Promise.resolve({id:'conv1',subject:'Portal question',messages:[]});
  return Promise.resolve({});
 });
 container=document.createElement('div');root=createRoot(container);
});
afterEach(async()=>{await act(async()=>root.unmount());});

test('customer communications opens the same assistant with historical conversations available',async()=>{
 await act(async()=>root.render(<Messages/>));
 expect(container.querySelector('[data-testid="unified-chat"]').parentElement.hidden).toBe(false);
 expect(container.querySelector('[data-testid="new-conversation"]')).toBeNull();
 await act(async()=>container.querySelector('[data-tab="messages"]').click());
 expect(api).toHaveBeenCalledWith('/conversations');
 expect(container.querySelector('[data-testid="unified-chat"]').parentElement.hidden).toBe(true);
});

test('portal timeline uses scoped messaging accounts and supports changing customer',async()=>{
 await act(async()=>root.render(<Messages/>));
 await act(async()=>container.querySelector('[data-tab="timeline"]').click());
 expect(container.querySelector('[data-testid="timeline"]').dataset.customer).toBe('c1');
 expect(container.querySelector('[data-testid="timeline"]').dataset.portal).toBe('true');
 await act(async()=>{const select=container.querySelector('[data-testid="communication-account"]');select.value='c2';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(container.querySelector('[data-testid="timeline"]').dataset.customer).toBe('c2');
 expect(api.mock.calls.some(([path])=>path.startsWith('/admin')||path==='/customers')).toBe(false);
 expect(container.querySelector('[data-tab="website"]')).toBeNull();
});

test('opening a conversation link from the timeline returns to its reply screen',async()=>{
 mockLocation={pathname:'/portal/messages',search:'?tab=timeline'};
 await act(async()=>root.render(<Messages/>));
 expect(container.querySelector('[data-testid="timeline"]')).not.toBeNull();
 mockLocation={pathname:'/portal/messages',search:'?conversation=conv1'};
 await act(async()=>root.render(<Messages/>));
 expect(container.querySelector('[data-testid="timeline"]')).toBeNull();
 expect(api).toHaveBeenCalledWith('/conversations/conv1');
 expect(api).toHaveBeenCalledWith('/conversations/conv1/read','POST');
 expect(container.querySelector('[data-testid="conversation-reply"]')).not.toBeNull();
});
