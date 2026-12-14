import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import SystemIndicator,{StatusProvider,useSystem} from './SystemIndicator';
import {currentStatus} from '../system-status-state';

jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('react-router-dom',()=>({Link:({to,children,...props})=><a href={to} {...props}>{children}</a>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node;
const sample=(state='operational')=>({at:new Date().toISOString(),state,stale:false,
 services:{shop:{state,reason:state==='operational'?'ok':'offline',ms:20}},security:{},operations:false});
function Probe(){const context=useSystem();return <><SystemIndicator portal/><button data-testid="retry" onClick={context.refresh}>Retry</button><output>{JSON.stringify(context.data||null)}</output></>;}
const render=()=>act(async()=>{root.render(<StatusProvider><Probe/></StatusProvider>);await Promise.resolve();});
const indicator=()=>node.querySelector('[data-testid="system-indicator"]');
beforeEach(()=>{
 jest.useFakeTimers();jest.setSystemTime(new Date('2026-12-14T12:00:00Z'));
 Object.defineProperty(document,'hidden',{configurable:true,value:false});
 Object.defineProperty(navigator,'onLine',{configurable:true,value:true});
 node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
});
afterEach(async()=>{if(root)await act(async()=>root.unmount());node.remove();jest.restoreAllMocks();jest.useRealTimers();jest.resetAllMocks();});
test('Monitor request failure is unknown/warning and a successful retry recovers',async()=>{
 api.mockRejectedValueOnce(new Error('Monitor unavailable')).mockResolvedValue(sample());
 await render();expect(indicator().dataset.state).toBe('warning');expect(indicator().title).toContain('Status not verified');
 await act(async()=>{node.querySelector('[data-testid="retry"]').click();await Promise.resolve();});
 expect(indicator().dataset.state).toBe('operational');expect(api).toHaveBeenCalledTimes(2);
});
test('Confirmed outage stays red, while stale evidence becomes warning across the page',async()=>{
 api.mockResolvedValue(sample('unavailable'));await render();expect(indicator().dataset.state).toBe('unavailable');
 Object.defineProperty(document,'hidden',{configurable:true,value:true});
 await act(async()=>jest.advanceTimersByTime(165000));
 expect(indicator().dataset.state).toBe('warning');expect(indicator().title).toContain('fresh check');
 const data=JSON.parse(node.querySelector('output').textContent);
 expect(data.stale).toBe(true);expect(data.services.shop).toEqual({state:'warning',reason:'not_checked',ms:null});
});
test('Explicit device offline is distinguished from a server outage and reconnect refreshes',async()=>{
 api.mockImplementation(async()=>sample());await render();
 await act(async()=>window.dispatchEvent(new Event('offline')));
 expect(indicator().dataset.state).toBe('unavailable');expect(indicator().title).toContain('Device offline');
 await act(async()=>{window.dispatchEvent(new Event('online'));await Promise.resolve();});
 expect(indicator().dataset.state).toBe('operational');
});
test('Unmount cancels the request and all four provider timers independently of React scheduling',async()=>{
 const timeouts=jest.spyOn(globalThis,'setTimeout'),intervals=jest.spyOn(globalThis,'setInterval');
 const clearTimeoutSpy=jest.spyOn(globalThis,'clearTimeout'),clearIntervalSpy=jest.spyOn(globalThis,'clearInterval');
 api.mockImplementation(()=>new Promise(()=>{}));await render();
 const signal=api.mock.calls[0][4];expect(signal.aborted).toBe(false);
 const handles=(spy,delays)=>spy.mock.calls.flatMap((args,index)=>delays.includes(args[1])?[spy.mock.results[index].value]:[]);
 const deadlines=handles(timeouts,[2500,10000]),polls=handles(intervals,[60000,15000]);
 expect(deadlines).toHaveLength(2);expect(polls).toHaveLength(2);
 await act(async()=>root.unmount());root=null;
 expect(signal.aborted).toBe(true);
 for(const handle of deadlines)expect(clearTimeoutSpy).toHaveBeenCalledWith(handle);
 for(const handle of polls)expect(clearIntervalSpy).toHaveBeenCalledWith(handle);
 await act(async()=>jest.advanceTimersByTime(180000));
 expect(api).toHaveBeenCalledTimes(1);
});
test('Expired observations are projected without mutating their recorded content',()=>{
 const original=sample();const expired=currentStatus(original,Date.now()+151000);
 expect(expired.services.shop.state).toBe('warning');expect(expired.at).toBe(original.at);
 expect(original.services.shop.state).toBe('operational');expect(currentStatus(original,Date.now())).toBe(original);
});
