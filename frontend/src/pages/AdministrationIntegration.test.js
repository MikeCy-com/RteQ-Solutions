import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Administration from './Administration';
import {api} from '../api';

let mockPermissions,mockInitialSearch;
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',user:{roles:['admin'],permissions:mockPermissions},t:key=>key,error:jest.fn()})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>({
 Link:({to,children,...props})=><a href={to} {...props}>{children}</a>,
 useSearchParams:()=>{const React=require('react');const [params,setParams]=React.useState(()=>new URLSearchParams(mockInitialSearch));return [params,value=>setParams(new URLSearchParams(value))];},
}));
jest.mock('../components/Elements',()=>({
 PageHeading:({title})=><h1>{title}</h1>,
 Tabs:({items,value,onChange})=><div role="tablist">{items.map(item=><button key={item.id} data-testid={'tab-'+item.id} aria-selected={item.id===value} onClick={()=>onChange(item.id)}>{item.label}</button>)}</div>,
 Button:({children,variant,...props})=><button {...props}>{children}</button>,
 Badge:({value})=><span>{value}</span>,Notice:({children})=><p>{children}</p>,Empty:()=>null,Modal:()=>null,Field:()=>null,DateText:()=>null,
}));
jest.mock('../components/EmailOutbox',()=>()=> <div data-testid="email-delivery-controls"/>);
jest.mock('../components/AiOutboxReview',()=>()=>null);
jest.mock('../components/FileScanReview',()=>()=>null);
jest.mock('../components/FileRetentionReview',()=>()=>null);
jest.mock('../components/LoyaltyProgramSettings',()=>()=>null);
jest.mock('../components/RoleCapabilityMatrix',()=>()=>null);
jest.mock('../components/UserPermissionOverrides',()=>()=>null);
jest.mock('../components/DealerAccessAdmin',()=>()=>null);
jest.mock('./PosWorkspace',()=>()=>null);
jest.mock('./AiSettings',()=>({__esModule:true,default:({embedded})=><div data-testid="ai-provider-controls" data-embedded={String(embedded)}/>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{mockPermissions=['settings.write','ai.manage','knowledge.write'];mockInitialSearch='tab=integrations';api.mockReset().mockResolvedValue({ai:false});container=document.createElement('div');root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());});

test('the actual Administration tabs open restored AI controls and existing email controls',async()=>{
 await act(async()=>root.render(<Administration/>));
 expect(container.querySelectorAll('.integration-directory article')).toHaveLength(7);
 await act(async()=>container.querySelector('[data-testid="tab-ai"]').click());
 expect(container.querySelectorAll('[data-testid="ai-provider-controls"]')).toHaveLength(1);
 expect(container.querySelector('[data-testid="ai-provider-controls"]').dataset.embedded).toBe('true');
 expect(container.querySelector('.integration-directory')).toBeNull();
 expect(container.querySelector('a[href="/workspace/knowledge"]')).not.toBeNull();
 await act(async()=>container.querySelector('[data-testid="tab-email_outbox"]').click());
 expect(container.querySelector('[data-testid="email-delivery-controls"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="ai-provider-controls"]')).toBeNull();
});

test('a legacy AI settings query opens the same controls directly',async()=>{
 mockInitialSearch='tab=ai_settings';
 await act(async()=>root.render(<Administration/>));
 expect(container.querySelector('[data-testid="administration-nav-integrations"]').getAttribute('aria-current')).toBe('page');
 expect(container.querySelector('[data-testid="tab-ai"]').getAttribute('aria-selected')).toBe('true');
 expect(container.querySelectorAll('[data-testid="ai-provider-controls"]')).toHaveLength(1);
});

test('an unavailable AI tab falls back to Overview without mounting provider controls',async()=>{
 mockPermissions=['settings.write'];mockInitialSearch='tab=integrations&integration=ai';
 await act(async()=>root.render(<Administration/>));
 expect(container.querySelector('[data-testid="tab-ai"]')).toBeNull();
 expect(container.querySelector('[data-testid="ai-provider-controls"]')).toBeNull();
 expect(container.querySelector('[data-testid="integration-overview"]')).not.toBeNull();
});
