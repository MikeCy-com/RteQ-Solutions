import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from './api';
import {useApp} from './context';
import {CartProvider,useCart} from './shop-context';

jest.mock('./api',()=>({api:jest.fn()}));
jest.mock('./context',()=>({useApp:jest.fn()}));
jest.mock('react-router-dom',()=>({useLocation:()=>({pathname:'/portal'}),Link:({to,children})=><a href={to}>{children}</a>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,node,cart;
function Inspect(){cart=useCart();return null;}
async function signIn(id){
 useApp.mockReturnValue({user:{id,roles:['customer']},language:'en',loading:false});
 await act(async()=>root.render(<CartProvider><Inspect/></CartProvider>));
}
const saved={items:[{product_id:'lead',quantity:1}],tag:'v1',idle:true};
beforeEach(()=>{node=document.createElement('div');root=createRoot(node);});
afterEach(async()=>{await act(async()=>root.unmount());api.mockReset();});

test('returning users can resume, and conflicting writes stop further saves',async()=>{
 api.mockResolvedValueOnce(saved).mockResolvedValueOnce({tag:'v2'}).mockRejectedValueOnce(new Error('stale'));
 await signIn('a');
 expect(node.querySelector('a').getAttribute('href')).toBe('/cart');
 await act(async()=>cart.add('lead'));
 expect(node.querySelector('a')).toBeNull();
 expect(api).toHaveBeenLastCalledWith('/shop/saved-cart','PUT',{owner:'a',tag:'v1',items:[{product_id:'lead',quantity:2}]});
 await act(async()=>cart.add('lead'));
 await act(async()=>cart.add('lead'));
 expect(api).toHaveBeenCalledTimes(3);
 expect(cart.count).toBe(4);
});
test('a late response cannot reveal another account’s cart',async()=>{
 let finish;
 api.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;})).mockResolvedValueOnce({items:[],tag:''});
 await signIn('a');
 await signIn('b');
 await act(async()=>finish(saved));
 expect(cart.count).toBe(0);
 expect(node.textContent).toBe('');
});
test('a payment return never deletes new items or writes an empty cart',async()=>{
 api.mockResolvedValueOnce(saved).mockResolvedValueOnce({...saved,checked_out:false})
    .mockResolvedValueOnce({tag:'v1',checked_out:true,items:[]});
 await signIn('a');
 await act(async()=>cart.paymentConfirmed());
 expect(cart.count).toBe(1);
 await act(async()=>cart.paymentConfirmed());
 expect(cart.count).toBe(0);
 expect(api.mock.calls.every(args=>args.length===1)).toBe(true);
});
