import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import CatalogFitmentSelector from './CatalogFitmentSelector';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({local:value=>value,error:()=>{}})}));
jest.mock('./Elements',()=>{
 const React=require('react');
 return {
  Field:({label,children})=>React.createElement('label',{},label,children),
  Badge:({value})=>React.createElement('span',{},value),
  Notice:({children})=>React.createElement('div',{},children),
 };
});

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('filters vehicle makes by the selected vehicle type and carries that type into intake',async()=>{
 api.mockResolvedValue([]);
 const onChange=jest.fn();
 const container=document.createElement('div');
 const root=createRoot(container);
 await act(async()=>{root.render(React.createElement(CatalogFitmentSelector,{enabled:true,services:[],language:'en',vehicleType:'car',onChange}));await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/tuning-catalog/public/vehicle-makes?vehicle_type=car');
 const select=container.querySelector('[data-testid="fitment-vehicle-type"]');
 await act(async()=>{select.value='van';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(onChange).toHaveBeenCalledWith(expect.objectContaining({vehicle_type:'van',catalog_variant_id:null}));
 await act(async()=>root.unmount());
});