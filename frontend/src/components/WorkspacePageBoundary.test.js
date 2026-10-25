import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {WorkspaceOutlet} from './WorkspacePageBoundary';

let mockBroken=false,mockPath='/workspace/first';
jest.mock('react-router-dom',()=>({useLocation:()=>({pathname:mockPath,search:''}),
 Outlet:()=>{if(mockBroken)throw new Error('Test page failure');return <p>Page loaded</p>;}}));
jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('render failures keep workspace navigation available and recover on retry or navigation',async()=>{
 const container=document.createElement('div'),root=createRoot(container),errors=jest.spyOn(console,'error').mockImplementation(()=>{});
 const render=()=>root.render(<><nav>Workspace menu</nav><WorkspaceOutlet/></>);
 try{
  mockBroken=true;await act(async()=>render());
  expect(container.textContent).toContain('Workspace menu');
  expect(container.querySelector('[data-testid="workspace-page-error"]')).not.toBeNull();
  mockBroken=false;await act(async()=>container.querySelector('button').click());
  expect(container.textContent).toContain('Page loaded');
  mockBroken=true;await act(async()=>render());
  mockPath='/workspace/second';mockBroken=false;await act(async()=>render());
  expect(container.querySelector('[data-testid="workspace-page-error"]')).toBeNull();
  expect(container.textContent).toContain('Page loaded');
 }finally{await act(async()=>root.unmount());errors.mockRestore();}
});
