import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SupportSLAPolicy from './SupportSLAPolicy';
import {api} from '../api';
import {useApp} from '../context';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,...props})=>ReactLib.createElement('button',props,children),Field:({label,children})=>ReactLib.createElement('label',null,label,children),Notice:({children})=>ReactLib.createElement('aside',null,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('support SLA stays inactive and assumes no business hours or targets until configured',async()=>{
 useApp.mockReturnValue({language:'en',error:jest.fn()});
 api.mockResolvedValueOnce({policy:null,record_version:0});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportSLAPolicy/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="support-sla-timezone"]').value).toBe('');
 expect(container.querySelector('[data-testid="support-sla-enabled"]').checked).toBe(false);
 expect(container.textContent).toContain('No response times or business hours are assumed');
 expect(container.querySelector('[data-testid="support-sla-day-mon"]').checked).toBe(false);
 expect(container.querySelector('[data-testid="support-sla-response-technical-normal"]').value).toBe('');
 await act(async()=>root.unmount());
});
