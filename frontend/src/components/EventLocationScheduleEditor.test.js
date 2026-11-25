import React,{act,useState} from 'react';
import {createRoot} from 'react-dom/client';
import EventLocationScheduleEditor from './EventLocationScheduleEditor';
import {newLocationBlock} from '../event-location-schedule';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let index=0;
beforeAll(()=>{
 Object.defineProperty(globalThis,'crypto',{configurable:true,value:{randomUUID:()=>`test-id-${++index}`}});
});
afterEach(()=>{document.body.innerHTML='';});

function Harness({initial=[]}){
 const[blocks,setBlocks]=useState(initial);
 return <EventLocationScheduleEditor blocks={blocks} onChange={setBlocks} greek={false} primaryVenue={{en:'Crete',el:'Κρήτη'}} primaryStart="2027-02-10T10:00"/>;
}
async function mount(initial=[]){
 const host=document.createElement('div');document.body.appendChild(host);
 const root=createRoot(host);
 await act(async()=>root.render(<Harness initial={initial}/>));
 return{host,root};
}

test('adds multiple independent location blocks during event creation',async()=>{
 const{host,root}=await mount();
 const add=host.querySelector('[data-testid="entry-add-location"]');
 expect(add).not.toBeNull();
 await act(async()=>add.click());
 expect(host.querySelectorAll('.event-location-block')).toHaveLength(1);
 expect(host.querySelector('[data-testid="entry-location-en-0"]').value).toBe('Crete');
 await act(async()=>add.click());
 expect(host.querySelectorAll('.event-location-block')).toHaveLength(2);
 expect(host.querySelector('[data-testid="entry-location-en-1"]').value).toBe('');
 await act(async()=>host.querySelector('[data-testid="entry-remove-location-0"]').click());
 expect(host.querySelectorAll('.event-location-block')).toHaveLength(1);
 await act(async()=>root.unmount());
});

test('another date at a venue preserves its bilingual name and session hours',async()=>{
 const first=newLocationBlock('first',{en:'Crete',el:'Κρήτη'},'2027-02-10','10:00','13:00');
 const{host,root}=await mount([first]);
 await act(async()=>host.querySelector('[data-testid="entry-copy-location-0"]').click());
 expect(host.querySelector('[data-testid="entry-location-en-1"]').value).toBe('Crete');
 expect(host.querySelector('[data-testid="entry-location-el-1"]').value).toBe('Κρήτη');
 expect(host.querySelector('[data-testid="entry-location-start-1"]').value).toBe('10:00');
 expect(host.querySelector('[data-testid="entry-location-date-1"]').value).toBe('2027-02-11');
 await act(async()=>root.unmount());
});
