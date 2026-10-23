import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import SupportSLAReport from './SupportSLAReport';
import {api} from '../api';
import {useApp} from '../context';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,...props})=>ReactLib.createElement('button',props,children),Notice:({children})=>ReactLib.createElement('aside',null,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('support SLA report displays aggregate compliance without customer fields',async()=>{
 useApp.mockReturnValue({language:'en',error:jest.fn()});
 api.mockResolvedValueOnce({tickets:3,first_response:{measured:2,on_time:1,breached:1,currently_overdue:1,compliance_percent:50,average_business_minutes:60},
  resolution:{measured:2,on_time:1,breached:1,currently_overdue:1,compliance_percent:50,average_business_minutes:90},
  by_category_priority:[{category:'technical',priority:'high',tickets:3,
   first_response:{measured:2,on_time:1,breached:1,currently_overdue:1,compliance_percent:50,average_business_minutes:60},
   resolution:{measured:2,on_time:1,breached:1,currently_overdue:1,compliance_percent:50,average_business_minutes:90}}]});
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<SupportSLAReport/>);await Promise.resolve();await Promise.resolve();});
 expect(container.querySelector('[data-testid="support-sla-report-technical-high"]')).not.toBeNull();
 expect(container.textContent).toContain('50%');
 expect(container.textContent).toContain('60');
 expect(container.textContent).not.toContain('private-customer');
 expect(api.mock.calls[0][0]).toContain('from_date=');
 await act(async()=>root.unmount());
});
