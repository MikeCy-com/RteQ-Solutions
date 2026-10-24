import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FileOrderRevisionRequest from './FileOrderRevisionRequest';
import {useApp} from '../context';
import {api} from '../api';

jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,variant,...props})=>ReactLib.createElement('button',props,children),
  DateText:({value})=>ReactLib.createElement('time',null,value),
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  FormActions:({busy,onClose})=>ReactLib.createElement('div',null,
   ReactLib.createElement('button',{type:'button',onClick:onClose},'cancel'),
   ReactLib.createElement('button',{type:'submit',disabled:busy},'save')),
  Modal:({open,children,title})=>open?ReactLib.createElement('section',{'aria-label':title},children):null,
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function render(item){
 useApp.mockReturnValue({error:jest.fn()});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<FileOrderRevisionRequest orderId="order-1" item={item} language="el" canRequest canReview onChanged={()=>{}}/>);});
 return {container,root};
}

test('customer revision quote details use Greek copy, not Hebrew',async()=>{
 const {container,root}=await render({id:'item-1',state:'fulfilled',customer_revision_requests:[{
  id:'request-1',status:'quote_issued',reason:'Please correct this item',quote_amount_tokens:250,
  quote_reason:'Additional diagnostics and calibration',
 }]});
 expect(container.textContent).toContain('Προσφορά: 250 tokens');
 expect(container.textContent).not.toMatch(/[\u0590-\u05ff]/);
 await act(async()=>root.unmount());
});

test('customer quote responses include the displayed version',async()=>{
 const {container,root}=await render({id:'item-1',state:'fulfilled',customer_revision_requests:[{
  id:'request-1',status:'quote_issued',quote_version:4,quote_amount_tokens:250,
  reason:'Please correct this item',quote_reason:'Additional diagnostics and calibration',
 }]});
 const confirm=jest.spyOn(window,'confirm').mockReturnValue(true);
 api.mockResolvedValue({ok:true});
 await act(async()=>{container.querySelector('[data-testid="accept-revision-quote-item-1"]').click();await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/file-orders/order-1/items/item-1/revision-requests/response','POST',{
  request_id:'request-1',quote_version:4,action:'accept_quote'
 });
 confirm.mockRestore();
 await act(async()=>root.unmount());
});

test('revision review options are Greek and preserve the three review decisions',async()=>{
 const {container,root}=await render({id:'item-1',state:'fulfilled',customer_revision_requests:[{
  id:'request-1',status:'pending',reason:'Please correct this item',
 }]});
 const reviewButton=container.querySelector('[data-testid="review-customer-revision-item-1"]');
 await act(async()=>reviewButton.dispatchEvent(new MouseEvent('click',{bubbles:true})));
 const options=[...container.querySelectorAll('option')].map(option=>option.textContent);
 expect(options).toEqual(['Έγκριση ως συμπεριλαμβανόμενη','Απαιτείται προσφορά πριν από την έναρξη εργασιών','Απόρριψη αιτήματος']);
 expect(container.textContent).not.toMatch(/[\u0590-\u05ff]/);
 await act(async()=>root.unmount());
});

test('cancelled revision quote state is localized in Greek',async()=>{
 const {container,root}=await render({id:'item-1',state:'fulfilled',customer_revision_requests:[{
  id:'request-1',status:'cancelled',billing_status:'released',reason:'Customer withdrew',
 }]});
 expect(container.textContent).toContain('Ακυρώθηκε');
 expect(container.textContent).not.toContain('cancelled');
 await act(async()=>root.unmount());
});
