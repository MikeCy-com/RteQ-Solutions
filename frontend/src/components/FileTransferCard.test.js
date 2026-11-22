import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FileTransferCard from './FileTransferCard';
import {uploadFileWithProgress} from '../api';

jest.mock('../api',()=>({uploadFileWithProgress:jest.fn()}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const render=async(override={})=>{
 const host=document.createElement('div'),root=createRoot(host);
 const onUploaded=jest.fn(),onError=jest.fn();
 await act(async()=>{root.render(<FileTransferCard orderId="order-1" role="input" category="original" language="en" testId="customer-file-transfer" onUploaded={onUploaded} onError={onError} {...override}/>);});
 return {host,root,onUploaded,onError};
};
afterEach(()=>{jest.resetAllMocks();Object.defineProperty(navigator,'onLine',{configurable:true,value:true});});

test('uploads original to the existing order and reports real progress',async()=>{
 Object.defineProperty(navigator,'onLine',{configurable:true,value:true});
 uploadFileWithProgress.mockImplementation(async(path,file,role,metadata,onProgress)=>{
  onProgress(57);onProgress(100);return {status:'quarantined',id:'asset-1'};
 });
 const {host,root,onUploaded}=await render();
 const input=host.querySelector('[data-testid="customer-file-transfer-input"]');
 const file=new File([new Uint8Array([0,1,2])],'original.ori',{type:'application/octet-stream'});
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 expect(uploadFileWithProgress).toHaveBeenCalledWith('/file-orders/order-1/upload',file,'input',{category:'original'},expect.any(Function),expect.anything());
 expect(onUploaded).toHaveBeenCalledTimes(1);
 expect(host.textContent).toMatch(/safety check in progress/i);
 await act(async()=>root.unmount());
});

test('offline hint permits an attempt; failed transfer can be retried by user',async()=>{
 Object.defineProperty(navigator,'onLine',{configurable:true,value:false});
 uploadFileWithProgress.mockRejectedValueOnce({code:'NETWORK',message:'Connection interrupted'})
   .mockResolvedValueOnce({status:'quarantined'});
 const {host,root}=await render();
 const input=host.querySelector('input');
 expect(input.disabled).toBe(false);
 expect(host.textContent).toMatch(/Connection may be unavailable/i);
 const file=new File(['original'],'read.bin');
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 expect(host.textContent).toMatch(/Connection interrupted/i);
 const retry=host.querySelector('[data-testid="customer-file-transfer-retry"]');
 expect(retry).not.toBeNull();
 expect(retry.disabled).toBe(false);
 await act(async()=>{
  Object.defineProperty(navigator,'onLine',{configurable:true,value:true});
  window.dispatchEvent(new Event('online'));
  retry.click();
  await Promise.resolve();
 });
 expect(uploadFileWithProgress).toHaveBeenCalledTimes(2);
 await act(async()=>root.unmount());
});

test('rejects an unsafe file before sending any network request',async()=>{
 const {host,root}=await render();
 const input=host.querySelector('input');
 const file=new File(['unsafe'],'payload.exe',{type:'application/octet-stream'});
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('[role="alert"]').textContent).toMatch(/under 20 MB/i);
 expect(uploadFileWithProgress).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});

test('technician output uses the same order and exact service item',async()=>{
 uploadFileWithProgress.mockResolvedValue({status:'quarantined'});
 const {host,root}=await render({role:'output',itemId:'service-item-77',category:'return_file',testId:'technician-transfer'});
 const input=host.querySelector('input');
 const file=new File(['modified'],'stage1.mod');
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 expect(uploadFileWithProgress).toHaveBeenCalledWith('/file-orders/order-1/upload',file,'output',{category:'return_file',item_id:'service-item-77'},expect.any(Function),expect.anything());
 await act(async()=>root.unmount());
});


test('successful server receipt is not retried when the order status refresh fails',async()=>{
 uploadFileWithProgress.mockResolvedValue({id:'asset-accepted',status:'quarantined'});
 const onUploaded=jest.fn().mockRejectedValue(new Error('refresh failed'));
 const onError=jest.fn();
 const {host,root}=await render({onUploaded,onError});
 const input=host.querySelector('input');
 const file=new File(['original'],'accepted.bin');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[file]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
  await Promise.resolve();
 });
 expect(uploadFileWithProgress).toHaveBeenCalledTimes(1);
 expect(onError).toHaveBeenCalledTimes(1);
 expect(host.textContent).toMatch(/file received, but its status could not be refreshed/i);
 expect(host.querySelector('[data-testid="customer-file-transfer-retry"]')).toBeNull();
 expect(host.textContent).toMatch(/safety check in progress/i);
 await act(async()=>root.unmount());
});


test('encrypted slave ZIP is refused with clear advice rather than misleading rename instructions',async()=>{
 const {host,root}=await render();
 const input=host.querySelector('input');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[new File(['data'],'slave.zip')]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(host.querySelector('[role="alert"]').textContent).toMatch(/not supported yet/i);
 expect(host.querySelector('[role="alert"]').textContent).toMatch(/do not rename/i);
 expect(uploadFileWithProgress).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});
