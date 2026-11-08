import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CmsVisualCanvas from './CmsVisualCanvas';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const row=(id)=>({id,kind:'text',enabled:true,title:{en:id.toUpperCase(),el:'Τίτλος'},description:{en:'Copy '+id,el:'Κείμενο'}});
function dragEvent(type){
 const event=new Event(type,{bubbles:true,cancelable:true});
 Object.defineProperty(event,'dataTransfer',{value:{setData:jest.fn(),effectAllowed:''}});
 return event;
}
test('homepage draft canvas reorders sections via drag handles',async()=>{
 const rows=[row('hero'),row('services'),row('training')],onChange=jest.fn(),onSelect=jest.fn();
 const host=document.createElement('div'),root=createRoot(host);
 await act(async()=>root.render(<CmsVisualCanvas sections={rows} selectedId="hero" onChange={onChange} onSelect={onSelect} language="en"/>));
 const source=host.querySelector('[data-testid="cms-canvas-section-training"] .cms-canvas-grab');
 const target=host.querySelector('[data-testid="cms-canvas-section-hero"]');
 await act(async()=>{source.dispatchEvent(dragEvent('dragstart'));target.dispatchEvent(dragEvent('drop'));});
 expect(onChange).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({id:'hero'})]));
 expect(onChange.mock.calls.at(-1)[0].map(x=>x.id)).toEqual(['training','hero','services']);
 await act(async()=>root.unmount());
});
test('inline WYSIWYG heading edits only the selected language',async()=>{
 const onChange=jest.fn(),host=document.createElement('div'),root=createRoot(host);
 await act(async()=>root.render(<CmsVisualCanvas sections={[row('hero')]} selectedId="hero"
  onSelect={jest.fn()} onChange={onChange} language="el"/>));
 const title=host.querySelector('[data-testid="cms-canvas-edit-hero-title"]');
 await act(async()=>{title.textContent='Νέα επικεφαλίδα';title.dispatchEvent(new FocusEvent('focusout',{bubbles:true}));});
 const change=onChange.mock.calls.at(-1)?.[0];
 expect(change?.[0].title).toEqual({en:'HERO',el:'Νέα επικεφαλίδα'});
 await act(async()=>root.unmount());
});
