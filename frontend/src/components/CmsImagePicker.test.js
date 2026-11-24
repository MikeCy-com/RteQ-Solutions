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
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'https://example.com/hero.jpg');input.dispatchEvent(new Event('input',{bubbles:true}));});
 expect(onChange).toHaveBeenCalledWith('https://example.com/hero.jpg');
 expect(uploadFile).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});

test('uploads valid images into CMS managed storage and uses returned reference',async()=>{
 uploadFile.mockResolvedValue({id:'asset-1',url:'/api/v1/media/asset-1',name:'photo.webp'});
 const {container,onChange,root}=await mount();
 const file=new File(['image bytes'],'photo.png',{type:'image/png'});
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{Object.defineProperty(input,'files',{configurable:true,value:[file]});input.dispatchEvent(new Event('change',{bubbles:true}));await Promise.resolve();});
 expect(uploadFile).toHaveBeenCalledWith('/cms/media',file,undefined,{},expect.objectContaining({onProgress:expect.any(Function)}));
 expect(onChange).toHaveBeenCalledWith('/api/v1/media/asset-1');
 await act(async()=>root.unmount());
});

test('shows live upload progress and clears it after confirmation',async()=>{
 let resolveUpload;
 uploadFile.mockReturnValue(new Promise(resolve=>{resolveUpload=resolve;}));
 const {container,root}=await mount();
 const file=new File(['image bytes'],'photo.jpg',{type:'image/jpeg'});
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[file]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 const progress=uploadFile.mock.calls[0][4].onProgress;
 await act(async()=>progress(43));
 expect(container.querySelector('[data-testid="test-image-progress"]').textContent).toContain('43%');
 await act(async()=>resolveUpload({id:'photo-1',url:'/api/v1/media/photo-1',name:'photo.webp'}));
 expect(container.querySelector('[data-testid="test-image-progress"]')).toBeNull();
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

test('an upload finishing after another edit uses the latest change callback',async()=>{
 let finish;
 uploadFile.mockReturnValue(new Promise(resolve=>{finish=resolve;}));
 const {container,onChange:previousChange,root}=await mount();
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[new File(['image'],'poster.jpg',{type:'image/jpeg'})]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 const latestChange=jest.fn();
 expect(container.querySelector('[data-testid="test-image"]').disabled).toBe(true);
 await act(async()=>root.render(<CmsImagePicker id="test-image" value="" onChange={latestChange}/>));
 await act(async()=>finish({id:'poster',url:'/api/v1/media/poster',name:'poster.webp'}));
 expect(previousChange).not.toHaveBeenCalled();
 expect(latestChange).toHaveBeenCalledWith('/api/v1/media/poster');
 await act(async()=>root.unmount());
});

test('closing an editor before upload finishes does not update its content',async()=>{
 let finish;
 uploadFile.mockReturnValue(new Promise(resolve=>{finish=resolve;}));
 const {container,onChange,root}=await mount();
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[new File(['image'],'poster.jpg',{type:'image/jpeg'})]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 await act(async()=>root.unmount());
 await act(async()=>finish({id:'poster',url:'/api/v1/media/poster',name:'poster.webp'}));
 expect(onChange).not.toHaveBeenCalled();
});

test('rerendering with a new context error callback does not reload the library',async()=>{
 api.mockResolvedValue([{id:'asset',url:'/api/v1/media/asset',name:'Existing'}]);
 const {container,onChange,root}=await mount();
 await act(async()=>container.querySelector('[data-testid="test-image-library"]').click());
 await act(async()=>root.render(<CmsImagePicker id="test-image" value="" onChange={onChange}/>));
 expect(api).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());
});

test.each([
 new File(['not an image'],'poster.svg',{type:'image/svg+xml'}),
 new File([],'empty.jpg',{type:'image/jpeg'}),
 new File([new Uint8Array(10*1024*1024+1)],'large.png',{type:'image/png'}),
])('rejects an unsupported, empty or oversized image before uploading: %s',async file=>{
 const {container,onChange,root}=await mount();
 const input=container.querySelector('[data-testid="test-image-upload"]');
 await act(async()=>{
  Object.defineProperty(input,'files',{configurable:true,value:[file]});
  input.dispatchEvent(new Event('change',{bubbles:true}));
 });
 expect(uploadFile).not.toHaveBeenCalled();
 expect(onChange).not.toHaveBeenCalled();
 await act(async()=>root.unmount());
});
