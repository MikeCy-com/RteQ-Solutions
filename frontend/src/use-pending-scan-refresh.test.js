import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {usePendingScanRefresh} from './use-pending-scan-refresh';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

function Monitor({pending,refresh}) {
 usePendingScanRefresh(pending,refresh,'test-order');
 return <span data-testid="scan-monitor">{pending?'scanning':'ready'}</span>;
}

test('refreshes only while an active file is quarantined and stops when clean',async()=>{
 jest.useFakeTimers();
 const refresh=jest.fn().mockResolvedValue({});
 const node=document.createElement('div');
 document.body.appendChild(node);
 const root=createRoot(node);
 try{
  await act(async()=>root.render(<Monitor pending refresh={refresh}/>));
  await act(async()=>{jest.advanceTimersByTime(15000);await Promise.resolve();});
  expect(refresh).toHaveBeenCalledTimes(1);
  await act(async()=>root.render(<Monitor pending={false} refresh={refresh}/>));
  await act(async()=>{jest.advanceTimersByTime(45000);await Promise.resolve();});
  expect(refresh).toHaveBeenCalledTimes(1);
 }finally{
  await act(async()=>root.unmount());
  node.remove();
  jest.useRealTimers();
 }
});

test('does not fetch while the document is hidden',async()=>{
 jest.useFakeTimers();
 const descriptor=Object.getOwnPropertyDescriptor(document,'visibilityState');
 Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
 const refresh=jest.fn().mockResolvedValue({});
 const node=document.createElement('div');
 document.body.appendChild(node);
 const root=createRoot(node);
 try{
  await act(async()=>root.render(<Monitor pending refresh={refresh}/>));
  await act(async()=>{jest.advanceTimersByTime(30000);await Promise.resolve();});
  expect(refresh).not.toHaveBeenCalled();
 }finally{
  await act(async()=>root.unmount());
  node.remove();
  if(descriptor)Object.defineProperty(document,'visibilityState',descriptor);
  jest.useRealTimers();
 }
});
