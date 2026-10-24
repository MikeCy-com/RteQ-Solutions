import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import RelationshipHistoryPanel from './RelationshipHistoryPanel';
import {api} from '../../api';
import {useApp} from '../../context';

jest.mock('../../api',()=>({api:jest.fn()}));
jest.mock('../../context',()=>({useApp:jest.fn()}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../Elements',()=>({DateText:({value})=><time>{value}</time>}));
jest.mock('../InlineError',()=>({InlineError:({error})=>error?<p role="alert">Could not load history</p>:null}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

test('relationship history shows transfer owner, reviewer, reason and date',async()=>{
 useApp.mockReturnValue({language:'en'});
 api.mockResolvedValueOnce([{id:'change-1',previous_org_name:'RTEQ',owner_org_name:'Dealer One',actor_name:'Admin User',reason:'Customer contract moved',created_at:'2026-10-01T10:00:00+00:00'}]);
 const container=document.createElement('div'),root=createRoot(container);
 await act(async()=>{root.render(<RelationshipHistoryPanel cid="customer-1" version={2}/>);await Promise.resolve();await Promise.resolve();});
 expect(api).toHaveBeenCalledWith('/customers/customer-1/360/relationship-history');
 expect(container.querySelector('[data-testid="c360-relationship-change-change-1"]')).not.toBeNull();
 expect(container.textContent).toContain('RTEQ → Dealer One');
 expect(container.textContent).toContain('Admin User');
 expect(container.textContent).toContain('Customer contract moved');
 expect(container.textContent).toContain('2026-10-01T10:00:00+00:00');
 await act(async()=>root.unmount());
});
