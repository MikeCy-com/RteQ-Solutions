import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../../api';
import {RecordsPanel} from './RecordsPanel';

jest.mock('../../api',()=>({api:jest.fn(),download:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({
 language:'en',error:jest.fn(),user:{permissions:['licenses.read','licenses.write','tools.read']}
})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../InlineError',()=>({InlineError:()=>null}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return{
  Button:({children,variant,...props})=>ReactLib.createElement('button',props,children),
  Modal:({open,children,title})=>open?ReactLib.createElement('div',{'data-testid':'record-modal'},
   ReactLib.createElement('h3',null,title),children):null,
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:()=>null,
  Badge:({value})=>ReactLib.createElement('span',null,value),
  DateText:({value})=>ReactLib.createElement('time',null,value),
 };
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const tools=[
 {id:'tool-a',name:'Autotuner',serial_number:'AT-001'},
 {id:'tool-b',name:'KESS',serial_number:'KS-002'}
];
const updates=[
 {id:'lic-a',tool_id:'tool-a',name:'Updates A',record_version:1,
  starts_at:'2026-01-01',ends_at:'2027-01-01',status:'active'},
 {id:'lic-b',tool_id:'tool-b',name:'Updates B',record_version:1,
  starts_at:'2026-01-01',ends_at:'2027-01-01',status:'active'}
];

async function display(kind,opts={}){
 api.mockImplementation(request=>{
  const path=request.split('?')[0];
  if(path.endsWith('/records/updates'))return Promise.resolve(updates);
  if(path.endsWith('/records/support-licenses'))return Promise.resolve([
   {id:'sup-customer',tool_id:null,name:'Customer-wide support',status:'active'},
   {id:'sup-tool-b',tool_id:'tool-b',name:'KESS support',status:'active'}
  ]);
  if(path.endsWith('/records/tools'))return Promise.resolve([
   {id:'tool-a',name:'Autotuner',serial_number:'AT-001',status:'active'}]);
  return Promise.resolve([]);
 });
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{
  root.render(<RecordsPanel cid="customer-1" kind={kind} version={0}
   canWrite onEdit={jest.fn()} refresh={jest.fn()}
   options={{tools}} toolFilter={opts.filter||''} onAssign={opts.onAssign}/>);
  await new Promise(resolve=>setTimeout(resolve,0));
 });
 return{container,root};
}
async function close(view){await act(async()=>view.root.unmount());view.container.remove();}

test('update licences are filtered to the selected purchased tool and show tool name, not opaque ID',async()=>{
 const view=await display('updates',{filter:'tool-a'});
 expect(view.container.querySelector('[data-testid="c360-updates-lic-a"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-updates-lic-b"]')).toBeNull();
 expect(view.container.querySelector('[data-testid="c360-lic-a-tool_id"]').textContent).toContain('Autotuner');
 expect(view.container.querySelector('[data-testid="c360-renew-lic-a"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-license-more-lic-a"]')).not.toBeNull();
 await close(view);
});

test('a tool-focused support view still explains customer-wide support eligibility',async()=>{
 const view=await display('support-licenses',{filter:'tool-a'});
 expect(view.container.querySelector('[data-testid="c360-support-licenses-sup-customer"]')).not.toBeNull();
 expect(view.container.querySelector('[data-testid="c360-support-licenses-sup-tool-b"]')).toBeNull();
 await close(view);
});

test('tool detail offers one navigation action to canonical licences rather than creating entitlement records',async()=>{
 const onAssign=jest.fn();
 const view=await display('tools',{onAssign});
 const trigger=view.container.querySelector('[data-testid="c360-open-tool-a"]');
 await act(async()=>trigger.click());
 expect(view.container.querySelector('[data-testid="c360-tool-assign-license"]').textContent)
  .toContain('Manage licences in Licence Hub');
 await act(async()=>view.container.querySelector('[data-testid="c360-tool-assign-license"]').click());
 expect(onAssign).toHaveBeenCalledWith(expect.objectContaining({id:'tool-a'}));
 await close(view);
});
