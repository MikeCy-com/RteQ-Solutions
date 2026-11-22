import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import EventRegistration from './EventRegistration';
import {publicApi} from '../api';
jest.mock('../api',()=>({publicApi:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en'})}));
jest.mock('react-router-dom',()=>({useParams:()=>({slug:'seminar'}),useSearchParams:()=>[new URLSearchParams()],Link:({to,children})=><a href={to}>{children}</a>}));
const sessions=[
 {id:'heraklion-18',location:{en:'GALAXY Hotel, Heraklion'},starts_at:'2099-12-07T16:00:00Z'},
 {id:'heraklion-19',location:{en:'GALAXY Hotel, Heraklion'},starts_at:'2099-12-07T17:00:00Z'},
 {id:'chania-18',location:{en:'Chania Chamber'},starts_at:'2099-12-08T16:00:00Z'},
];
let container,root;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;container=document.createElement('div');document.body.append(container);root=createRoot(container);publicApi.mockReset();publicApi.mockResolvedValue({title:{en:'Crete seminar'},description:{en:'Choose your venue'},status:'scheduled',sessions});});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();});
const select=async(label,value)=>{await act(async()=>{const el=container.querySelector(`select[aria-label="${label}"]`);el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}));});};
test('filters dates and times by location and submits the selected slot',async()=>{
 await act(async()=>root.render(<EventRegistration/>));
 const loc=container.querySelector('[aria-label="Location"]');
 await select('Location',loc.options[1].value);
 const time=container.querySelector('[aria-label="Time"]');
 expect(Array.from(time.options).map(o=>o.textContent)).toEqual(['Select time','18:00','19:00']);
 await select('Time','heraklion-19');
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(publicApi).toHaveBeenLastCalledWith('/public/events/seminar/registration','POST',expect.objectContaining({session_id:'heraklion-19'}));
 expect(container.textContent).toContain('Registration received');
 expect(container.textContent).toContain('GALAXY Hotel, Heraklion');
});
test('changing location clears a previously selected appointment',async()=>{
 await act(async()=>root.render(<EventRegistration/>));
 const loc=container.querySelector('[aria-label="Location"]');
 await select('Location',loc.options[1].value);await select('Time','heraklion-19');
 await select('Location',loc.options[2].value);
 expect(container.querySelector('[aria-label="Time"]').value).toBe('');
 expect(container.querySelector('button[type="submit"]').disabled).toBe(true);
 expect(container.querySelector('[aria-label="Time"]').textContent).not.toContain('19:00');
 await select('Time','chania-18');
 expect(container.querySelector('button[type="submit"]').disabled).toBe(false);
});
test('past sessions cannot be selected',async()=>{
 publicApi.mockResolvedValue({title:{en:'Past event'},status:'scheduled',sessions:[{...sessions[0],starts_at:'2020-01-01T12:00:00Z'}]});
 await act(async()=>root.render(<EventRegistration/>));
 expect(container.textContent).toContain('No upcoming appointment times');
 expect(container.querySelector('button[type="submit"]').disabled).toBe(true);
});
test('duplicate registration does not claim a newly selected appointment was booked',async()=>{
 await act(async()=>root.render(<EventRegistration/>));
 const loc=container.querySelector('[aria-label="Location"]');
 await select('Location',loc.options[1].value);await select('Time','heraklion-19');
 publicApi.mockResolvedValue({already_registered:true});
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(container.textContent).toContain('Contact us to change your existing appointment');
 expect(container.querySelector('.contact-success').textContent).not.toContain('GALAXY Hotel');
});
