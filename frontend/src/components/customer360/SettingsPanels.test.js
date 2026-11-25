import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../../api';
import {SettingsPanel} from './SettingsPanels';

jest.mock('../../api',()=>({api:jest.fn(),uploadFile:jest.fn(),download:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {
  Button:({children,...props})=>ReactLib.createElement('button',props,children),
  Modal:()=>null,FormActions:()=>null,Badge:()=>null,DateText:()=>null
 };
});
jest.mock('../InlineError',()=>({InlineError:()=>null}));
jest.mock('./RecordForm',()=>({Fields:()=>null}));
jest.mock('./ReviewAndAlerts',()=>({MigrationReview:()=>null}));
jest.mock('./RelationshipHistoryPanel',()=>({RelationshipHistoryPanel:()=>null}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
async function view(canWrite){
 api.mockReset();api.mockResolvedValue([]);
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<SettingsPanel cid="customer-1" customer={{
  id:'customer-1',record_version:2,status:'active',portal_enabled:true,
  mobile_enabled:false,file_services_enabled:true
 }} version={0} options={{}} refresh={jest.fn()} canWrite={canWrite}/>));
 await act(async()=>await Promise.resolve());
 return{container,root};
}
async function close(v){await act(async()=>v.root.unmount());v.container.remove();}

test('settings reader sees a correct read-only state without blocked save or migration-admin request',async()=>{
 const v=await view(false);
 expect(v.container.querySelector('[data-testid="c360-settings-readonly"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="c360-save-settings"]')).toBeNull();
 expect(v.container.textContent).toContain('Yes');
 expect(v.container.textContent).toContain('No');
 expect(api).not.toHaveBeenCalledWith('/customers/customer-1/360/linked/migration');
 await close(v);
});

test('authorised settings writer retains the mutation form and migration review',async()=>{
 const v=await view(true);
 expect(v.container.querySelector('[data-testid="c360-save-settings"]')).not.toBeNull();
 expect(v.container.querySelector('[data-testid="c360-settings-readonly"]')).toBeNull();
 expect(api).toHaveBeenCalledWith('/customers/customer-1/360/linked/migration');
 await close(v);
});
