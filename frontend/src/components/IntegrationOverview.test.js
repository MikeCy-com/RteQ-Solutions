import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import {AIIntegrationSettings,IntegrationOverview} from './IntegrationOverview';

let mockPermissions=[],mockLanguage='en';
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:mockLanguage,user:{permissions:mockPermissions},t:key=>key})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=><a href={to} {...props}>{children}</a>}));
jest.mock('./Elements',()=>({Badge:({value})=><span>{value}</span>,Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('./InlineError',()=>({InlineError:({error})=>error?<p role="alert">{error.message}</p>:null}));
jest.mock('../pages/AiSettings',()=>({__esModule:true,default:({embedded})=><div data-testid="ai-provider-controls" data-embedded={String(embedded)}/>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{api.mockReset();mockPermissions=['settings.write','ai.manage','ai.use','knowledge.write','payments.events.view','remote.read','sales.social.manage'];mockLanguage='en';container=document.createElement('div');root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());});

test('restores all original integration entries with working, permission-scoped destinations',async()=>{
 api.mockResolvedValue({ai:false,email:false,scanner:false,private_storage:true,transactions:true,remote:false,card_payments:false});
 await act(async()=>root.render(<IntegrationOverview/>));
 expect(container.querySelectorAll('article')).toHaveLength(7);
 const links=[...container.querySelectorAll('a')].map(link=>link.getAttribute('href'));
 expect(links).toEqual(expect.arrayContaining([
  '/workspace/settings?tab=integrations&integration=ai','/workspace/knowledge',
  '/workspace/settings/integrations/ai','/workspace/settings?tab=integrations&integration=email_outbox',
  '/workspace/settings?tab=integrations&integration=file_scans','/workspace/settings?tab=integrations&integration=file_retention',
  '/workspace/settings?tab=integrations&integration=social_accounts','/workspace/remote',
 ]));
 expect(container.querySelector('[data-testid="integration-card-ai"]').textContent).toContain('inactive');
 expect(container.querySelector('[data-testid="integration-card-transactions"]').textContent).toContain('active');
});

test('keeps provider configuration links hidden without both required permissions',async()=>{
 mockPermissions=['settings.write'];api.mockResolvedValue({});
 await act(async()=>root.render(<IntegrationOverview/>));
 expect([...container.querySelectorAll('a')].some(link=>link.getAttribute('href').endsWith('integration=ai'))).toBe(false);
 expect(container.textContent).toContain('AI & Knowledge');
});

test('does not report failed capability checks as active and allows retry',async()=>{
 api.mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValueOnce({ai:true});
 await act(async()=>root.render(<IntegrationOverview/>));
 expect(container.querySelector('[role="alert"]').textContent).toBe('Connection lost');
 expect(container.textContent).toContain('Not checked');
 await act(async()=>container.querySelector('button').click());
 expect(container.querySelector('[role="alert"]')).toBeNull();
 expect(container.querySelector('[data-testid="integration-card-ai"]').textContent).toContain('active');
});

test('the AI tab embeds one provider-control set and keeps knowledge and assistant workflows accessible',async()=>{
 await act(async()=>root.render(<AIIntegrationSettings/>));
 expect(container.querySelectorAll('[data-testid="ai-provider-controls"]')).toHaveLength(1);
 expect(container.querySelector('[data-testid="ai-provider-controls"]').dataset.embedded).toBe('true');
 expect([...container.querySelectorAll('a')].map(link=>link.getAttribute('href'))).toEqual([
  '/workspace/knowledge','/workspace/settings/integrations/ai','/workspace/settings/integrations/ai/connectors',
 ]);
});
