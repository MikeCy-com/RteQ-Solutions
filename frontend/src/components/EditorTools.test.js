import React,{act,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import {useDraftRecovery} from './useDraftRecovery';
import RevisionCompare,{changesBetween} from './RevisionCompare';
import {publishingChecks} from './shop/PublishingChecklist';
import SuperAdminOverview from './SuperAdminOverview';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({user:{id:'writer'},language:'en'})}));
jest.mock('./OperationalHealth',()=>()=> <div>Health checks</div>);
jest.mock('react-router-dom',()=>({Link:({to,children})=><a href={to}>{children}</a>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
beforeEach(()=>{
 jest.useFakeTimers();
 node=document.createElement('div');document.body.appendChild(node);
 root=createRoot(node);
});
afterEach(async()=>{
 await act(async()=>root.unmount());node.remove();
 jest.useRealTimers();api.mockReset();
});
const render=element=>act(async()=>{root.render(element);});
const click=s=>act(async()=>{node.querySelector(s).click();});
const advance=()=>act(async()=>{jest.advanceTimersByTime(1500);});
function Form(){
 const [title,setTitle]=useState('Saved');
 const copy=useDraftRecovery('site','site',4,{title},title!=='Saved',v=>setTitle(v.title));
 return <div>{copy.notice}<b>{title}</b><button id="change" onClick={()=>setTitle('Changed')}>Edit</button>
  <button id="finish" onClick={()=>{copy.clear();setTitle('Saved');}}>Save</button></div>;
}
test('only changed forms autosave and the real save clears the matching copy',async()=>{
 api.mockImplementation(async(path,method)=>method==='PUT'?{tag:'tag1',saved:new Date().toISOString()}:{});
 await render(<Form/>);await advance();
 expect(api).toHaveBeenCalledTimes(1);
 await click('#change');await advance();
 expect(api).toHaveBeenCalledWith('/editor/recovery/site/site','PUT',{base:4,previous:null,data:{title:'Changed'}});
 await click('#finish');await advance();
 expect(api).toHaveBeenCalledWith('/editor/recovery/site/site?tag=tag1','DELETE');
 expect(api.mock.calls.filter(c=>c[1]==='PUT')).toHaveLength(1);
});
test('recovery requires a deliberate choice and never submits the main form',async()=>{
 api.mockResolvedValue({base:4,tag:'tag',saved:new Date().toISOString(),data:{title:'Recovered'}});
 await render(<Form/>);await advance();
 expect(node.querySelector('b').textContent).toBe('Saved');
 await click('[data-testid="recover-copy"]');
 expect(node.querySelector('b').textContent).toBe('Recovered');
 expect(api).toHaveBeenCalledTimes(1);
});
test('stale copies can be compared but cannot overwrite newer revisions',async()=>{
 api.mockResolvedValue({base:3,tag:'tag',saved:new Date().toISOString(),data:{title:'Older'}});
 await render(<Form/>);
 expect(node.querySelector('[data-testid="recover-copy"]')).toBeNull();
 expect(node.querySelector('table').textContent).toContain('Older');
 await click('#change');await advance();expect(api).toHaveBeenCalledTimes(1);
});
test('the checklist distinguishes missing links, compatible tools, optional SEO and image alt text',()=>{
 const p={product_type:'update_license',image:'/photo',alt:{en:'Tool'},license_definition_ids:[]};
 const check=(key,defs)=>publishingChecks(p,defs).find(c=>c.key===key);
 expect(check('licence',[]).problem).toContain('Link');
 expect(check('image',[]).problem).toContain('EL');
 expect(check('seo',[]).required).toBe(false);
 p.license_definition_ids=['def'];p.eligible_tool_ids=['tool'];
 const definition={id:'def',requires_tool:true,status:'active',eligible_product_ids:['other']};
 expect(check('tools',[definition]).problem).toContain('permitted');
 expect(check('tools',[{...definition,eligible_product_ids:['tool']}]).problem).toBe('');
 expect(publishingChecks({product_type:'physical'}).some(c=>c.key==='licence')).toBe(false);
 expect(publishingChecks({product_type:'support_license',support_scope:'customer'}).some(c=>c.key==='tools')).toBe(false);
});
test('compare arbitrary versions and nested values without duplicating publication data',async()=>{
 const v1={title:{en:'One'},publication:{title:'Hidden'},revision:1};
 const v2={title:{en:'Two'},revision:2};
 expect(changesBetween(v1,v2)).toEqual([{field:'title › en',before:'One',after:'Two'}]);
 await render(<RevisionCompare current={{...v2,revision:3,title:{en:'Three'}}} history={[{snapshot:v2},{snapshot:v1}]}/>);
 const pick=node.querySelector('select');
 await act(async()=>{pick.value='2';pick.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(Array.from(node.querySelectorAll('td')).map(t=>t.textContent)).toEqual(['One','Three']);
});
test('overview distinguishes an unavailable count from zero and links to the review queue',async()=>{
 api.mockResolvedValue({counts:{site:0,entries:3,products:null},checked:new Date().toISOString()});
 await render(<SuperAdminOverview el={false}/>);
 expect(node.querySelector('a[href="/workspace/cms?tab=review_queue"] strong').textContent).toBe('3');
 expect(node.querySelector('a[href="/workspace/cms"] strong').textContent).toBe('0');
 expect(node.textContent).toContain('Unavailable');
 expect(node.textContent).toContain('Health checks');
});
