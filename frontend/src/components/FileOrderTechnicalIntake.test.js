
import {hasTechnicalIntakeData} from '../file-order-technical-intake';

test('detects customer-reported intake without treating empty defaults as edits', () => {
  expect(hasTechnicalIntakeData({vehicle:{},control_units:[]})).toBe(false);
  expect(hasTechnicalIntakeData({vehicle:{make:'Audi',model_year:2022},control_units:[]})).toBe(true);
  expect(hasTechnicalIntakeData({vehicle:{},control_units:[{unit_type:'ecu',manufacturer:'Bosch'}]})).toBe(true);
});

import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FileOrderTechnicalIntake from './FileOrderTechnicalIntake';

jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Field:({label,children})=>ReactLib.createElement('label',null,label,children),
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
 };
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('file intake captures ECU/HW/SW and uses active administrator-managed read methods',async()=>{
 const onChange=jest.fn();
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileOrderTechnicalIntake language="en"
  value={{vehicle:{},control_units:[]}} onChange={onChange}
  readMethods={[
   {id:'method-a',code:'alientech',name:{en:'Alientech',el:'Alientech'},status:'active'},
   {id:'method-old',code:'retired',name:{en:'Retired',el:'Ανενεργή'},status:'inactive'},
  ]}/>));
 const choice=container.querySelector('[data-testid="file-intake-read-method"]');
 expect(choice.querySelectorAll('option')).toHaveLength(2);
 expect(choice.textContent).toContain('Alientech');
 expect(choice.textContent).not.toContain('Retired');
 await act(async()=>{choice.value='method-a';choice.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(onChange).toHaveBeenCalledWith(expect.objectContaining({
  vehicle:expect.objectContaining({read_method_id:'method-a'})
 }));
 expect(container.querySelector('[data-testid="file-intake-hardware_number"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="file-intake-software_number"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="file-intake-ecu_type"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="file-intake-license_plate"]')).not.toBeNull();
 await act(async()=>root.unmount());container.remove();
});


test('Other Tool asks for a device name and clears stale text when the method changes',async()=>{
 const onChange=jest.fn();
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileOrderTechnicalIntake language="en"
  value={{vehicle:{read_method_id:'other-1',other_read_tool_name:'My programmer'},control_units:[]}}
  onChange={onChange}
  readMethods={[
   {id:'other-1',code:'other-tool',name:{en:'Other tool',el:'Άλλο'},status:'active'},
   {id:'flex-1',code:'flex',name:{en:'FLEX',el:'FLEX'},status:'active'}
  ]}/>));
 const custom=container.querySelector('[data-testid="file-intake-other-read-tool"]');
 expect(custom).not.toBeNull();
 expect(custom.required).toBe(true);
 expect(custom.value).toBe('My programmer');
 const selection=container.querySelector('[data-testid="file-intake-read-method"]');
 await act(async()=>{
  selection.value='flex-1';
  selection.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(onChange).toHaveBeenCalledWith(expect.objectContaining({
  vehicle:expect.objectContaining({read_method_id:'flex-1',other_read_tool_name:''})
 }));
 await act(async()=>root.unmount());container.remove();
});
