import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,publicApi} from '../api';
import WebsiteChatInbox from './WebsiteChatInbox';
import ChatTranscript from './ChatTranscript';

const mockError=jest.fn();
jest.mock('../api',()=>({api:jest.fn(),publicApi:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:mockError,
 user:{id:'operator',roles:['customer_support'],permissions:['message.read','message.write']}})}));
jest.mock('react-router-dom',()=>({useLocation:()=>({search:''})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
const get=id=>node.querySelector('[data-testid="'+id+'"]');
const click=async id=>act(async()=>get(id).click());
beforeEach(()=>{
 node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
 api.mockReset();publicApi.mockReset();mockError.mockReset();
});
afterEach(()=>{act(()=>root.unmount());node.remove();});

test('the agent sees each draft only in its original conversation and takes a waiting chat',async()=>{
 const rows=['one','two'].map(id=>({id,name:id,status:'waiting_agent',assignment_revision:0}));
 api.mockImplementation(async(path,method,payload)=>{
  if(path.includes('?queue='))return rows;
  const chat=rows.find(item=>path.includes('/'+item.id));
  if(method==='POST'){
   expect(payload).toEqual({action:'claim',assignment_revision:0});
   rows[0]={...chat,status:'human',assigned_user_id:'operator',assignment_revision:1};
   return {};
  }
  return {chat,messages:[{id:'m',role:'user',body:'Visitor '+chat.id}]};
 });
 await act(async()=>root.render(<WebsiteChatInbox/>));
 await click('website-chat-one');
 const input=node.querySelector('textarea');
 await act(async()=>{
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(input,'Private draft');
  input.dispatchEvent(new Event('input',{bubbles:true}));
 });
 await click('website-chat-two');
 expect(node.querySelector('textarea').value).toBe('');
 await click('website-chat-one');
 expect(node.querySelector('textarea').value).toBe('Private draft');
 await click('chat-claim');
 expect(get('chat-release')).toBeTruthy();
 expect(get('chat-ownership').textContent).toContain('Assigned to you');
 expect(mockError).not.toHaveBeenCalled();
});

test('an older response cannot replace the selected visitor',async()=>{
 let resolveFirst;
 const pending=new Promise(resolve=>{resolveFirst=resolve;});
 const chats=['one','two'].map(id=>({id,name:id,status:'waiting_agent'}));
 api.mockImplementation(async path=>path.includes('?queue=')?chats:path.endsWith('/one')?pending:
  {chat:{...chats[1],assigned_user_id:'other'},messages:[]});
 await act(async()=>root.render(<WebsiteChatInbox/>));
 await click('website-chat-one');await click('website-chat-two');
 await act(async()=>resolveFirst({chat:chats[0],messages:[]}));
 expect(node.querySelector('.rteq-inbox-person h3').textContent).toBe('two');
 expect(node.querySelector('textarea')).toBeNull();
});

test.each(['guest','account','staff'])('older %s turns remain after polling without duplicating recent replies',async audience=>{
 const response={messages:[{id:'a',body:'Old'}],has_earlier:false};
 api.mockResolvedValue(response);publicApi.mockResolvedValue(response);
 const render=messages=><ChatTranscript audience={audience} chatId="thread" language="en" token="guest-only"
  messages={messages} hasEarlier renderTurn={msg=><span key={msg.id}>{msg.body}</span>}/>;
 const recent={id:'b',body:'New'};
 await act(async()=>root.render(render([recent])));
 await click('earlier-chat-turns');
 if(audience==='guest'){
  expect(publicApi).toHaveBeenCalledWith('/public/chat/thread/history?before=b','POST',{token:'guest-only'});
  expect(api).not.toHaveBeenCalled();
 }else expect(api).toHaveBeenCalledWith('/'+audience+'/website-chats/thread?before=b');
 await act(async()=>root.render(render([recent,{id:'c',body:'Latest'}])));
 expect(node.textContent).toBe('OldNewLatest');
});
