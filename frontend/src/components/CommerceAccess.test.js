import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import {searchSources} from './AdminSearch';
import RolePreview,{compareCapabilities} from './RolePreview';
import LicenceTargets,{eligibleTools} from './shop/LicenceTargets';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',local:o=>o.en,t:key=>key,
 config:{admin_nav:[{id:'support',label_key:'Support menu',permission:'support.read'}]}})}));
jest.mock('./Elements',()=>({Modal:()=>null}));
jest.mock('react-router-dom',()=>({Link:({children})=><span>{children}</span>,useLocation:()=>({})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
beforeEach(()=>{node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);});
afterEach(()=>{act(()=>root.unmount());node.remove();});

test('preview follows proposed permissions without mutating role grants',()=>{
 const role={role:'custom_lead',scope_profile:'technician',permissions:['file.read']};
 const draft=['support.read'];
 expect(compareCapabilities(role.permissions,draft)).toEqual({removed:['file.read'],added:['support.read'],kept:[]});
 act(()=>root.render(<RolePreview current={role} roles={[role]} draft={draft}/>));
 expect(node.textContent).toContain('Support menu');
 expect(node.textContent).toContain('technician');
 expect(node.textContent).toContain('Removed');
 expect(role.permissions).toEqual(['file.read']);
});

test('workspace search respects source permissions and account destinations',()=>{
 expect(searchSources(['shop.licenses.view'],false)).toEqual([]);
 const [crm,products,licenses]=searchSources(['customer.read','support.read','finance.read','licenses.read','shop.licenses.view','shop.products.view'],false);
 expect(crm.map({id:'c',matched_by:['invoice_number']}).path).toBe('/workspace/customers/c?section=accounting');
 expect(crm.map({id:'c',matched_targets:[{kind:'ticket_number',id:'a/b'}]}).path).toBe('/workspace/support/a%2Fb');
 expect(products.map({sku:'A B'}).path).toBe('/workspace/shop/products?q=A%20B');
 expect(licenses.map({customer_id:'c',kind:'updates',tool_id:'t'}).path).toBe('/workspace/customers/c?section=licenses&license=updates&tool=t');
});

test('licence selector only offers the intersection and keeps old choices for explicit removal',()=>{
 const tools=[{id:'one',sku:'A1',title:{en:'First'}},{id:'two',sku:'B2',title:{en:'Second'}}];
 const defs=[{id:'d1',status:'active',requires_tool:true,eligible_product_ids:['one','two']},
  {id:'d2',status:'active',requires_tool:true,eligible_product_ids:['two']}];
 const product={eligible_tool_ids:['one'],license_definition_ids:['d1','d2']};
 const change=jest.fn();
 expect(eligibleTools(tools,defs,['missing'])).toBeNull();
 act(()=>root.render(<LicenceTargets tools={tools} product={product} definitions={defs} onChange={change}/>));
 expect(node.querySelectorAll('input[type="checkbox"]')).toHaveLength(1);
 expect(node.textContent).toContain('Check compatibility');
 expect(node.textContent).toContain('Second · B2');
 expect(change).not.toHaveBeenCalled();
 act(()=>node.querySelector('button').click());
 expect(change).toHaveBeenCalledWith([]);
});

test('licence selector loads later tools and retains a previously selected device',async()=>{
 api.mockResolvedValueOnce([{id:'next',title:{en:'Next device'},sku:'TEST-2'}]);
 const product={eligible_tool_ids:['next'],license_definition_ids:['d']};
 const definitions=[{id:'d',status:'active',requires_tool:true,eligible_product_ids:['next']}];
 act(()=>root.render(<LicenceTargets product={product} tools={[]} definitions={definitions}
  nextAfter="last/id" onChange={jest.fn()} canManage={false}/>));
 expect(node.textContent).toContain('Not loaded yet');
 await act(async()=>{node.querySelector('[data-testid="more-licence-tools"]').click();});
 expect(api).toHaveBeenCalledWith('/shop/products/select?after=last%2Fid');
 expect(node.textContent).toContain('Next device');
 expect(node.querySelector('input[type="checkbox"]').checked).toBe(true);
 expect(node.querySelector('[data-testid="more-licence-tools"]')).toBeNull();
});
