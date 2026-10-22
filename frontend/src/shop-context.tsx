import React,{createContext,useContext,useState} from 'react';
import {addCartItem,normalizeCartItems,setCartItemQuantity} from './shop-cart';

type Item={product_id:string;variant_id?:string;quantity:number};
type Cart={items:Item[];count:number;add:(id:string,variantId?:string)=>void;quantity:(id:string,n:number,variantId?:string)=>void;clear:()=>void};
const Context=createContext<Cart>(null!);
export const useCart=()=>useContext(Context);

export const CartProvider=({children}:{children:React.ReactNode})=>{
 const[items,setItems]=useState<Item[]>(()=>{
  try{return normalizeCartItems(JSON.parse(localStorage.getItem('rteq-cart')||'[]'));}
  catch{return [];}
 });
 const save=(rows:Item[])=>{setItems(rows);localStorage.setItem('rteq-cart',JSON.stringify(rows));};
 const add=(id:string,variantId?:string)=>save(addCartItem(items,id,variantId));
 const quantity=(id:string,n:number,variantId?:string)=>save(setCartItemQuantity(items,id,n,variantId));
 return <Context.Provider value={{items,count:items.reduce((sum,item)=>sum+item.quantity,0),add,quantity,clear:()=>save([])}}>{children}</Context.Provider>;
};
