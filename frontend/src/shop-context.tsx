import React,{createContext,useContext,useState,useRef,useEffect} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {useApp} from './context';
import {appMode} from './app-mode';
import {api} from './api';
import {addCartItem,normalizeCartItems,setCartItemQuantity} from './shop-cart';

type Item={product_id:string;variant_id?:string;quantity:number};
type Cart={items:Item[];count:number;add:(id:string,variantId?:string)=>void;quantity:(id:string,n:number,variantId?:string)=>void;clear:()=>void;paymentConfirmed?:()=>void};
const Context=createContext<Cart>(null!);
export const useCart=()=>useContext(Context);

export const CartProvider=({children}:{children:React.ReactNode})=>{
 const {user,loading,language}=useApp();
 const owner=user?.roles?.some((role:string)=>['customer','dealer'].includes(role))?user.id:'';
 const {pathname}=useLocation();
 const el=language==='el',cartPath=el?'/el/cart':'/cart';
 const [cart,setCart]=useState<{owner:string;items:Item[]}>({owner:'',items:[]});
 const [reminder,setReminder]=useState(false),[warning,setWarning]=useState('');
 const pending=useRef<Promise<void>>(Promise.resolve());
 const account=useRef(''),revision=useRef<string|null>(null),generation=useRef(0);
 const current=useRef<Item[]>([]);
 const invalidate=()=>{generation.current++;};
 const items=cart.owner===owner?cart.items:[];
 const update=(rows:Item[])=>{current.current=rows;setCart({owner,items:rows});};
 const store=(rows:Item[])=>{
  const token=generation.current;
  pending.current=pending.current.then(async()=>{
   if(token!==generation.current||revision.current===null)return;
   try{
    const reply=await api('/shop/saved-cart','PUT',{owner,items:rows,tag:revision.current});
    if(token===generation.current)revision.current=reply.tag;
   }catch{
    if(token===generation.current){
     revision.current=null;
     setWarning(el?'Δεν αποθηκεύτηκαν οι αλλαγές. Ελέγξτε το καλάθι.':'Cart changes were not saved across devices. Review before reloading.');
    }
   }
  });
 };
 useEffect(()=>{
  if(loading)return;
  const token=++generation.current;
  const guest=account.current===''?current.current:[];
  account.current=owner;revision.current=null;setWarning('');setReminder(false);
  if(!owner){
   let rows:Item[]=[];
   if(!user){try{rows=normalizeCartItems(JSON.parse(localStorage.getItem('rteq-cart')||'[]'));}catch{}}
   update(rows);
   return;
  }
  update(guest);
  pending.current=(async()=>{
   try{
    const data=await api('/shop/saved-cart');
    if(token!==generation.current)return;
    if(typeof data.tag!=='string')throw new Error();
    revision.current=data.tag;
    const saved=normalizeCartItems(data.items);
    const additions=current.current;
    const merged=normalizeCartItems([...saved,...additions]);
    if(additions.length&&merged.length<new Set([...saved,...additions].map(row=>JSON.stringify([row.product_id,row.variant_id]))).size){
     revision.current=null;
     setWarning(el?'Το καλάθι είναι γεμάτο.':'Saved cart is full. Review the current cart separately.');
     return;
    }
    update(merged);
    if(data.removed)setWarning(el?'Αφαιρέθηκαν μη διαθέσιμα προϊόντα.':'Unavailable products were left out of the recovered cart.');
    setReminder(Boolean(data.idle&&saved.length&&!additions.length));
    if(additions.length){
     store(merged);
     try{localStorage.removeItem('rteq-cart');}catch{}
    }
   }catch{
    if(token===generation.current)setWarning(el?'Ανάκτηση μη διαθέσιμη.':'Cross-device cart recovery is unavailable.');
   }
  })();
  return invalidate;
 },[owner,loading,user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
 const save=(rows:Item[])=>{
  update(rows);setReminder(false);
  if(owner){if(revision.current!==null)store(rows);}
  else if(!user){try{localStorage.setItem('rteq-cart',JSON.stringify(rows));}catch{}}
 };
 const add=(id:string,variantId?:string)=>save(addCartItem(current.current,id,variantId));
 const quantity=(id:string,n:number,variantId?:string)=>save(setCartItemQuantity(current.current,id,n,variantId));
 // Reconcile against this account's actual orders. A payment return URL
 // alone cannot establish that the current cart was the one purchased.
 const paymentConfirmed=async()=>{
  if(!owner)return;
  const token=generation.current;
  await pending.current;
  const tag=revision.current,rows=current.current;
  if(token!==generation.current||!tag||!rows.length)return;
  try{
   const data=await api('/shop/saved-cart');
   if(token===generation.current&&tag===revision.current&&rows===current.current&&
      data.tag===tag&&data.checked_out===true){
    update([]);setReminder(false);
   }
  }catch{ /* Keep the cart while the network is unavailable. */ }
 };
 const inCart=/[/]cart[/]?$/.test(pathname);
 return <Context.Provider value={{items,count:items.reduce((sum,item)=>sum+item.quantity,0),add,quantity,clear:()=>{if(current.current.length)save([]);},paymentConfirmed}}>
  {!appMode&&owner&&cart.owner===owner&&reminder&&items.length>0&&!inCart&&!pathname.startsWith('/workspace')&&!pathname.includes('/payment')&&
   <aside className="cart-recovery" data-testid="cart-recovery">
    <Link to={cartPath} onClick={()=>setReminder(false)}>{el?'Συνέχεια αγορών':'Resume your cart'} ({items.length}) →</Link>
    <button type="button" onClick={()=>setReminder(false)}>{el?'Αργότερα':'Later'}</button>
   </aside>}
  {inCart&&owner&&warning&&<p role="status" className="cart-recovery">{warning}</p>}
  {children}
 </Context.Provider>;
};
