import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,ApiError} from './api';
import {AppProvider,useApp} from './context';

jest.mock('./api',()=>({...jest.requireActual('./api'),api:jest.fn()}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const config={brand:{accent:'#f97316'},labels:{en:{}}};
function Probe(){const{user,refreshUser}=useApp();return <><p data-testid="user">{user?.id||'signed-out'}</p><button onClick={()=>refreshUser().catch(()=>{})}>Refresh session</button></>;}
let root,container;
beforeEach(()=>{api.mockReset();container=document.createElement('div');root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());});

test('session service failure during startup shows a retry screen instead of pretending signed-out',async()=>{
 api.mockImplementation(path=>path==='/public/config'?Promise.resolve(config):Promise.reject(new ApiError('Unavailable','NETWORK',0)));
 await act(async()=>root.render(<AppProvider><Probe/></AppProvider>));
 expect(container.querySelector('[data-testid="connection-error"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="user"]')).toBeNull();
});

test('an intermittent session refresh failure preserves the current identity',async()=>{
 api.mockImplementation(path=>path==='/public/config'?Promise.resolve(config):Promise.resolve({user:{id:'admin-1'},csrf:'proof'}));
 await act(async()=>root.render(<AppProvider><Probe/></AppProvider>));
 api.mockRejectedValueOnce(new ApiError('Unavailable','NETWORK',0));
 await act(async()=>container.querySelector('button').click());
 expect(container.querySelector('[data-testid="user"]').textContent).toBe('admin-1');
});

test('an expired session clears the identity on refresh',async()=>{
 api.mockImplementation(path=>path==='/public/config'?Promise.resolve(config):Promise.resolve({user:{id:'admin-1'},csrf:'proof'}));
 await act(async()=>root.render(<AppProvider><Probe/></AppProvider>));
 api.mockRejectedValueOnce(new ApiError('Expired','SESSION_EXPIRED',401));
 await act(async()=>container.querySelector('button').click());
 expect(container.querySelector('[data-testid="user"]').textContent).toBe('signed-out');
});
