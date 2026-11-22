import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {originalFileState,customerCanSubmit} from './FileOrderJourney';
import FileOrderJourney from './FileOrderJourney';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const order=(status='draft',files=[],requires_file=true)=>({
 order_no:'FILE-2027-001',status,items:[{id:'item-1',requires_file}],assets:files,
});

test('an uploaded original remains blocked while quarantined',()=>{
 const d=order('draft',[{role:'input',category:'original',status:'quarantined'}]);
 expect(originalFileState(d)).toBe('scanning');
 expect(customerCanSubmit(d)).toBe(false);
});

test('only clean original unlocks submission of an original-required service',()=>{
 const d=order();
 expect(originalFileState(d)).toBe('missing');
 expect(customerCanSubmit(d)).toBe(false);
 d.assets.push({role:'input',category:'supporting_attachment',status:'clean'});
 expect(customerCanSubmit(d)).toBe(false);
 d.assets.push({role:'input',category:'original',status:'clean'});
 expect(originalFileState(d)).toBe('clean');
 expect(customerCanSubmit(d)).toBe(true);
});

test('services without required originals can submit their draft',()=>{
 expect(customerCanSubmit(order('draft',[],false))).toBe(true);
 expect(customerCanSubmit(order('submitted',[],false))).toBe(false);
});

test('customer progress explains scan hold and gives manual refresh action',async()=>{
 const host=document.createElement('div'),root=createRoot(host),refresh=jest.fn();
 await act(async()=>root.render(<FileOrderJourney order={order('draft',[{role:'input',category:'original',status:'quarantined'}])} language="en" onRefresh={refresh}/>));
 expect(host.textContent).toMatch(/security check/i);
 expect(host.textContent).toMatch(/submission becomes available/i);
 await act(async()=>host.querySelector('button').click());
 expect(refresh).toHaveBeenCalledTimes(1);
 await act(async()=>root.unmount());
});
