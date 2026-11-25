import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import FileServices from './FileServices';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  useNavigate:()=>jest.fn(),
  useLocation:()=>({pathname:globalThis.__fileServicesPath||'/workspace/files'}),
  Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),
 };
});
jest.mock('../context',()=>({useApp:()=>({
 t:key=>key,error:jest.fn(),user:{id:'user-1',customer_ids:[],permissions:globalThis.__fileServicesPermissions||[]},
 local:value=>typeof value==='string'?value:value?.en||'',language:'en',
})}));
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  PageHeading:({title,action})=>ReactLib.createElement('header',null,ReactLib.createElement('h1',null,title),action),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Tabs:({items,value,onChange})=>ReactLib.createElement('nav',null,items.map(item=>ReactLib.createElement('button',{key:item.id,onClick:()=>onChange(item.id),'data-testid':`tab-${item.id}`},item.label))),
  Modal:({open,title,children})=>open?ReactLib.createElement('section',{'data-testid':'file-service-request-modal'},ReactLib.createElement('h2',null,title),children):null,
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',disabled:busy,onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Empty:({title})=>ReactLib.createElement('div',null,title||'empty'),
  DateText:()=>null,
  Notice:({children})=>ReactLib.createElement('aside',null,children),
 };
});
jest.mock('./TuningVehicleDatabase',()=>()=>null);
jest.mock('./UnifiedFileOrderQueue',()=>{
 const ReactLib=jest.requireActual('react');
 return ()=>ReactLib.createElement('div',{'data-testid':'staff-file-order-queue'});
});
jest.mock('../components/CatalogFitmentSelector',()=>()=>null);
jest.mock('../components/FileOrderTechnicalIntake',()=>({
 __esModule:true,default:()=>null,hasTechnicalIntakeData:()=>false,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function renderAt(path,services=[],permissions=[],orders=[]){
 globalThis.__fileServicesPath=path;globalThis.__fileServicesPermissions=permissions;
 api.mockImplementation(request=>request==='/file-services'?Promise.resolve(services):
  request.startsWith('/file-orders/page')?Promise.resolve({items:orders,next_cursor:null}):Promise.resolve([]));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{
  root.render(<FileServices/>);
  await new Promise(resolve=>setTimeout(resolve,0));
 });
 return {container,root};
}

test('staff work from the unified order queue and cannot create a customer file order',async()=>{
 const{container,root}=await renderAt('/workspace/files');
 expect(container.querySelector('[data-testid="staff-file-order-queue"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="request-file-service"]')).toBeNull();
 await act(async()=>root.unmount());
});

test('portal customers can request a file service from their account',async()=>{
 const{container,root}=await renderAt('/portal/files');
 const request=container.querySelector('[data-testid="request-file-service"]');
 expect(request).not.toBeNull();
 await act(async()=>request.click());
 expect(container.querySelector('[data-testid="file-service-request-modal"]')).not.toBeNull();
 await act(async()=>root.unmount());
});

const exampleService={
 id:'svc1',name:{en:'ECU Stage 1',el:'ECU Stage 1'},description:{en:'ECU calibration review',el:'Έλεγχος ECU'},
 category:'ECU',token_price:120,status:'active',requires_file:true,fields:[],technician_skills:[]
};

test('customers can browse a separate live service price list and preselect a service',async()=>{
 const{container,root}=await renderAt('/portal/files/services',[exampleService]);
 const list=container.querySelector('[data-testid="file-service-price-list"]');
 expect(list).not.toBeNull();
 expect(list.textContent).toContain('120');
 expect(list.textContent).toContain('ECU Stage 1');
 await act(async()=>container.querySelector('[data-testid="request-service-svc1"]').click());
 expect(container.querySelector('[data-testid="file-service-request-modal"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="file-order-total-credits"]').textContent).toContain('120');
 await act(async()=>root.unmount());container.remove();
});

test('catalogue staff can reach create and removal actions, and read-method settings',async()=>{
 const{container,root}=await renderAt('/workspace/files/services',[exampleService],['catalog.write']);
 expect(container.querySelector('[data-testid="add-file-service"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="remove-service-svc1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="tab-read_methods"]')).not.toBeNull();
 await act(async()=>container.querySelector('[data-testid="tab-read_methods"]').click());
 expect(container.querySelector('[data-testid="file-read-methods"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="add-file-read-method"]')).not.toBeNull();
 await act(async()=>root.unmount());container.remove();
});


test('closed customer history links to the report-a-problem flow for free aftercare',async()=>{
 const order={id:'order-closed-1',order_no:'FS-001',vehicle:'VW Golf',
  customer_name:'Customer',token_total:120,status:'fulfilled',created_at:'2026-11-24T12:00:00Z'};
 const{container,root}=await renderAt('/portal/files',[],[],[order]);
 expect(container.querySelector('[data-testid="closed-file-order-order-closed-1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="reopen-file-order-order-closed-1"]').getAttribute('href'))
  .toBe('/portal/files/order-closed-1');
 expect(container.textContent).toContain('Closed · Delivered');
 expect(container.textContent).toContain('Report a problem');
 await act(async()=>root.unmount());container.remove();
});

test('customer history distinguishes reopened free revisions from closed orders',async()=>{
 const order={id:'order-reopened-1',order_no:'FS-002',vehicle:'VW Polo',
  customer_name:'Customer',token_total:120,status:'revision_requested',created_at:'2026-11-24T12:00:00Z'};
 const{container,root}=await renderAt('/portal/files',[],[],[order]);
 expect(container.textContent).toContain('Reopened · Revision');
 expect(container.querySelector('[data-testid="closed-file-order-order-reopened-1"]')).toBeNull();
 await act(async()=>root.unmount());container.remove();
});

test('portal file orders use customer-friendly cards and open the original order',async()=>{
 const orders=[{id:'order-42',order_no:'FS-2026-0042',status:'draft',
  customer_name:'Garage',vehicle:'BMW 320d',token_total:12,
  items:[{name:{en:'Original calibration review',el:'Έλεγχος αρχείου'}}]}];
 const{container,root}=await renderAt('/portal/files',[],[],orders);
 expect(container.querySelector('[data-testid="customer-file-order-cards"]')).not.toBeNull();
 expect(container.textContent).toMatch(/your original file. in the right hands/i);
 expect(container.textContent).toMatch(/BMW 320d/);
 expect(container.textContent).toMatch(/continue request/i);
 expect(container.querySelector('[data-testid="open-file-order-order-42"]').getAttribute('href'))
  .toBe('/portal/files/order-42');
 await act(async()=>root.unmount());
});
