import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import AiSettings from './AiSettings';
import {api} from '../api';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',t:k=>k})}));
jest.mock('../hooks',()=>({useResourceEffect:(fn,deps)=>require('react').useEffect(fn,deps)}));
jest.mock('../components/AiShared',()=>({AiNav:()=>null}));
jest.mock('../components/InlineError',()=>({InlineError:()=>null}));
jest.mock('../components/Elements',()=>({
 Button:({variant,...props})=><button {...props}/>,Field:({children})=><label>{children}</label>,
 Notice:({children})=><p>{children}</p>,Modal:({open,children})=>open?<div>{children}</div>:null,
 PageHeading:()=>null,DateText:()=>null,Badge:()=>null
}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('settings select the active provider and preserve an explicit knowledge opt-out',async()=>{
 const data={active_provider:'compatible',revision:4,daily_limit:40,max_output_tokens:1000,timeout_seconds:30,knowledge_only_enabled:false,enabled:false,
  providers:['openai','compatible'].map(id=>({id,name:id,model:id+'-model',protocol:id,base_url:'https://example.test',validated:false,key_configured:false}))};
 api.mockResolvedValue(data);
 const host=document.createElement('div'),root=createRoot(host);
 const get=id=>host.querySelector('[data-testid="'+id+'"]');
 await act(async()=>root.render(<AiSettings embedded/>));
 expect(get('ai-provider-model').value).toBe('compatible-model');
 expect(get('ai-live-mode').textContent).toContain('Off');
 expect(get('ai-knowledge-only').checked).toBe(false);
 expect(get('ai-enable-generation').disabled).toBe(true);
 await act(async()=>get('ai-knowledge-only').click());
 expect(get('ai-save-gateway').disabled).toBe(false);
 expect(get('ai-provider-model').disabled).toBe(true);
 await act(async()=>root.unmount());
});

test('Super Admin can independently enable FAQ matching, staff signals and a reset',async()=>{
 api.mockResolvedValue({active_provider:'openai',revision:4,daily_limit:40,max_output_tokens:1000,timeout_seconds:30,
  knowledge_only_enabled:true,enabled:false,can_manage_learning:true,learning_counts:{support:5},
  providers:[{id:'openai',name:'OpenAI',model:'test',protocol:'openai',base_url:'https://example.test',validated:false,key_configured:false}]});
 const host=document.createElement('div'),root=createRoot(host);
 const get=id=>host.querySelector('[data-testid="'+id+'"]');
 await act(async()=>root.render(<AiSettings embedded/>));
 expect(get('learn-from-staff').checked).toBe(false);
 expect(get('website-faq-enabled').checked).toBe(false);
 expect(get('ai-save-gateway').disabled).toBe(true);
 await act(async()=>get('learn-from-staff').click());
 expect(get('ai-save-gateway').disabled).toBe(false);
 expect(get('website-faq-enabled').checked).toBe(false);
 await act(async()=>get('website-faq-enabled').click());
 expect(get('website-faq-enabled').checked).toBe(true);
 expect(host.textContent).toContain('Support 5');
 api.mockResolvedValueOnce({topics:{},languages:{ro:{answers:4,handoffs:1}},awaiting_agent:3,waiting_15m:2,assigned:5,
  review:{pending:3,changes:2,resolutions:1,due:0}});
 await act(async()=>get('assistant-insights').querySelector('button').click());
 expect(get('assistant-review-stats').querySelector('a').getAttribute('href')).toBe('/workspace/knowledge?review=pending');
 expect(get('assistant-inbox-stats').querySelector('a').getAttribute('href')).toBe('/workspace/messages?tab=live&queue=waiting_agent');
 expect(get('assistant-language-stats').textContent).toContain('Română');
 await act(async()=>root.unmount());
});
