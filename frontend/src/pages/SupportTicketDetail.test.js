import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,uploadFileWithProgress} from '../api';
import SupportTicketDetail from './SupportTicketDetail';

jest.mock('../api',()=>({api:jest.fn(),download:jest.fn(),uploadFile:jest.fn(),uploadFileWithProgress:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({t:key=>key,error:jest.fn(),language:'en',user:{id:'manager-1',roles:['customer_support'],permissions:['support.read','support.write','support.assign']}})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('react-router-dom',()=>{
 const ReactLib=jest.requireActual('react');
 return {Link:({to,children,...props})=>ReactLib.createElement('a',{...props,href:to},children),useLocation:()=>({pathname:'/workspace/support/ticket-1'}),useParams:()=>({id:'ticket-1'})};
});
jest.mock('../components/Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Badge:({value})=>ReactLib.createElement('span',null,value),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Notice:({children})=>ReactLib.createElement('aside',null,children),
  PageHeading:({title,subtitle})=>ReactLib.createElement('header',null,title,subtitle),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('limits skill based ticket assignment options to technicians who match every required skill',async()=>{
 const ticket={id:'ticket-1',ticket_no:'RT-1',subject:'ECU calibration',description:'Please calibrate this ECU',customer_name:'Example customer',category:'technical',priority:'normal',status:'open',eligible:true,assigned_user_id:'tech-1',required_technician_skills:['ecu calibration'],messages:[],created_at:'2026-10-23T10:00:00Z'};
 api.mockImplementation((path,method)=>{
  if(path==='/support/tickets/ticket-1')return Promise.resolve(ticket);
  if(path==='/support/technicians')return Promise.resolve({skill_options:['diagnostics','ecu calibration'],technicians:[
   {id:'tech-1',name:'Qualified technician',technician_skills:['ecu calibration'],workload_count:1},
   {id:'tech-2',name:'Other technician',technician_skills:['diagnostics'],workload_count:0},
  ]});
  if(path==='/support/tickets/ticket-1/assign'&&method==='POST')return Promise.resolve({ok:true});
  return Promise.reject(new Error(`Unexpected request: ${path}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportTicketDetail/>);await Promise.resolve();await Promise.resolve();});
 const selector=container.querySelector('[data-testid="ticket-technician"]');
 expect(selector.querySelector('option[value="tech-1"]')).not.toBeNull();
 expect(selector.querySelector('option[value="tech-2"]')).toBeNull();
 await act(async()=>root.unmount());
});
test('shows ticket attachment status, gates downloads until clean, and accepts follow-up uploads',async()=>{
 const ticket={id:'ticket-1',ticket_no:'RT-1',subject:'ECU calibration',description:'Please calibrate this ECU',customer_name:'Example customer',category:'technical',priority:'normal',status:'open',eligible:true,assigned_user_id:'tech-1',required_technician_skills:['ecu calibration'],messages:[],attachments:[
  {id:'clean-file',original_filename:'photo.png',size:2048,status:'clean',created_at:'2026-10-23T10:00:00Z'},
  {id:'scanning-file',original_filename:'trace.log',size:1024,status:'quarantined',created_at:'2026-10-23T10:01:00Z'},
 ],created_at:'2026-10-23T10:00:00Z'};
 api.mockImplementation(path=>{
  if(path==='/support/tickets/ticket-1')return Promise.resolve(ticket);
  if(path==='/support/technicians')return Promise.resolve({skill_options:[],technicians:[]});
  return Promise.reject(new Error(`Unexpected request: ${path}`));
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportTicketDetail/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="support-attachment-clean-file"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="support-attachment-scanning-file"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="download-support-attachment-clean-file"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="download-support-attachment-scanning-file"]')).toBeNull();
 expect(container.querySelector('[data-testid="support-attachment-upload"]')).not.toBeNull();
 await act(async()=>root.unmount());
});

test('shows snapshotted business-hour response and resolution targets on a ticket',async()=>{
 const ticket={id:'ticket-1',ticket_no:'RT-1',subject:'ECU calibration',description:'Please calibrate this ECU',customer_name:'Example customer',category:'technical',priority:'normal',status:'open',eligible:true,messages:[],created_at:'2026-10-23T10:00:00Z',sla:{configured:true,first_response_due_at:'2026-10-23T11:00:00Z',resolution_due_at:'2026-10-26T10:00:00Z',first_response_state:'pending',resolution_state:'paused',resolution_paused:true}};
 api.mockImplementation(path=>path==='/support/tickets/ticket-1'?Promise.resolve(ticket):path==='/support/technicians'?Promise.resolve({technicians:[],skill_options:[]}):Promise.reject(new Error(`Unexpected request: ${path}`)));
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportTicketDetail/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="support-ticket-sla"]')).not.toBeNull();
 expect(container.textContent).toContain('Support targets');
 expect(container.textContent).toContain('First response');
 expect(container.textContent).toContain('paused');
 await act(async()=>root.unmount());
});


test('uploads remaining valid support files if one attachment fails',async()=>{
 const ticket={id:'ticket-1',ticket_no:'RT-1',subject:'Upload report',description:'Diagnostic screenshots',customer_name:'Garage',category:'technical',priority:'normal',status:'open',eligible:true,messages:[],attachments:[],created_at:'2026-10-23T10:00:00Z'};
 api.mockImplementation(path=>path==='/support/tickets/ticket-1'?Promise.resolve(ticket)
  :path==='/support/technicians'?Promise.resolve({technicians:[],skill_options:[]})
  :Promise.reject(new Error('Unexpected '+path)));
 uploadFileWithProgress.mockReset();
 uploadFileWithProgress.mockImplementation(async(path,file,role,metadata,onProgress)=>{
  onProgress(50);
  if(file.name==='first.pdf')throw new Error('Unavailable');
  return {id:'uploaded-second'};
 });
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportTicketDetail/>);await Promise.resolve();await Promise.resolve();});
 const input=container.querySelector('[data-testid="support-attachment-upload"]');
 expect(input.accept).toContain('.webp');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[
   new File(['first'],'first.pdf',{type:'application/pdf'}),
   new File(['second'],'second.webp',{type:'image/webp'})
  ]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
  await Promise.resolve();await Promise.resolve();await Promise.resolve();
 });
 expect(uploadFileWithProgress).toHaveBeenCalledTimes(2);
 expect(uploadFileWithProgress.mock.calls[1][0]).toBe('/support/tickets/ticket-1/attachments');
 expect(uploadFileWithProgress.mock.calls[1][4]).toEqual(expect.any(Function));
 await act(async()=>root.unmount());
});
