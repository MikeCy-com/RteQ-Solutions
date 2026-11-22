import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CmsImagePicker from './CmsImagePicker';
import {api,uploadFile} from '../api';

jest.mock('../api',()=>({api:jest.fn(),uploadFile:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

async function mount(onChange=jest.fn(),value=''){
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>{root.render(<CmsImagePicker id="test-image" value={value} onChange={onChange}/>);});
 return {container,root,onChange};
}
afterEach(()=>{jest.clearAllMocks();document.body.innerHTML='';});

test('retains existing image URL input without uploading',async()=>{
 const {container,onChange,root}=await mount(jest.fn(),'/brand/hero.jpg');
 const input=container.querySelector('[data-testid="test-image"]');
 expect(input.value).toBe('/brand/hero.jpg');
 await act(async()=>{input.value='https://example.com/hero.jpg';input.dispatchEvent(new Event('input',{bubbles:true}));});
 expect(uploadFile).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});

test('uploads valid images into CMS managed storage and uses returned reference',async()=>{
 uploadFile.mockResolvedValue({id:'asset-1',url:'/api/v1/media/asset-1',name:'photo.webp'});
 const {container,onChange,root}=await mount();
 const file=new File(['image bytes'],'photo.png',{type:'image/png'});
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 expect(uploadFile).toHaveBeenCalledWith('/cms/media',file);
 expect(onChange).toHaveBeenCalledWith('/api/v1/media/asset-1');
 await act(async()=>root.unmount());
});

test('selects images from existing media library',async()=>{
 api.mockResolvedValue([{id:'asset-2',url:'/api/v1/media/asset-2',name:'Existing'}]);
 const {container,onChange,root}=await mount();
 await act(async()=>{container.querySelector('[data-testid="test-image-library"]').click();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/cms/media');
 await act(async()=>container.querySelector('[aria-label="Existing"]').click());
 expect(onChange).toHaveBeenCalledWith('/api/v1/media/asset-2');
 await act(async()=>root.unmount());
});
