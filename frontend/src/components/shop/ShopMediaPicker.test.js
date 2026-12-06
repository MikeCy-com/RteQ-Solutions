import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ShopMediaPicker from './ShopMediaPicker';
import {api,uploadFile} from '../../api';
import {toast} from 'sonner';

jest.mock('../../api',()=>({api:jest.fn(),uploadFile:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('sonner',()=>({toast:{error:jest.fn(),success:jest.fn()}}));
jest.mock('../Elements',()=>{
 const ReactLib=jest.requireActual('react');
 return {Button:({children,variant,...props})=>ReactLib.createElement('button',props,children)};
});
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function mount(onChange=jest.fn(),urls=[]){
 api.mockResolvedValue([]);
 const container=document.createElement('div');
 document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{root.render(<ShopMediaPicker urls={urls} onChange={onChange}/>);await Promise.resolve();});
 return {container,root,onChange};
}
afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

async function select(container,files){
 const input=container.querySelector('[data-testid="shop-media-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:files});
  input.dispatchEvent(new Event('change',{bubbles:true}));
  await Promise.resolve();await Promise.resolve();
 });
}

test('keeps successful Shop photos even when another file fails',async()=>{
 uploadFile.mockImplementation(async(_path,file,_role,_metadata,options)=>{
  options.onProgress(50);
  if(file.name==='bad.png')throw new Error('Invalid picture');
  return {id:file.name,url:'/api/v1/media/'+file.name,name:file.name};
 });
 const {container,onChange,root}=await mount();
 await select(container,[
  new File(['ok'],'first.png',{type:'image/png'}),
  new File(['bad'],'bad.png',{type:'image/png'}),
  new File(['ok'],'last.webp',{type:'image/webp'})
 ]);
 expect(uploadFile).toHaveBeenCalledTimes(3);
 expect(onChange).toHaveBeenLastCalledWith([
  '/api/v1/media/first.png','/api/v1/media/last.webp']);
 expect(toast.error).toHaveBeenCalled();
 expect(toast.success).toHaveBeenCalled();
 await act(async()=>root.unmount());
});

test('does not start overlapping image batches before busy state renders',async()=>{
 let release;
 uploadFile.mockReturnValue(new Promise(resolve=>{release=resolve;}));
 const {container,root}=await mount();
 const file=new File(['photo'],'image.png',{type:'image/png'});
 const input=container.querySelector('[data-testid="shop-media-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[file]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(uploadFile).toHaveBeenCalledTimes(1);
 const progress=uploadFile.mock.calls[0][4].onProgress;
 await act(async()=>{progress(45);});
 expect(container.querySelector('[data-testid="shop-media-upload-progress"]').textContent).toContain('45%');
 await act(async()=>release({id:'image',url:'/api/v1/media/image',name:'image.png'}));
 await act(async()=>root.unmount());
});

test('invalid image formats do not reach the API',async()=>{
 const {container,onChange,root}=await mount();
 await select(container,[new File(['bad'],'bad.svg',{type:'image/svg+xml'})]);
 expect(uploadFile).not.toHaveBeenCalled();
 expect(onChange).not.toHaveBeenCalled();
 expect(toast.error).toHaveBeenCalled();
 await act(async()=>root.unmount());
});
