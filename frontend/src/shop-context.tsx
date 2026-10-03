import React,{createContext,useContext,useState} from 'react';
type Item={product_id:string;quantity:number};
type Cart={items:Item[];count:number;add:(id:string)=>void;quantity:(id:string,n:number)=>void;clear:()=>void};
const Context=createContext<Cart>(null!);
export const useCart=()=>useContext(Context);
export const CartProvider=({children}:{children:React.ReactNode})=>{const[items,setItems]=useState<Item[]>(()=>{try{return JSON.parse(localStorage.getItem('rteq-cart')||'[]').filter((i:any)=>typeof i.product_id==='string'&&Number.isInteger(i.quantity)&&i.quantity>0&&i.quantity<=20).slice(0,30);}catch{return [];}});
 const save=(rows:Item[])=>{setItems(rows);localStorage.setItem('rteq-cart',JSON.stringify(rows));};
 const add=(id:string)=>{const exists=items.find(i=>i.product_id===id);save(exists?items.map(i=>i.product_id===id?{...i,quantity:Math.min(i.quantity+1,20)}:i):[...items,{product_id:id,quantity:1}]);};
 return <Context.Provider value={{items,count:items.reduce((s,i)=>s+i.quantity,0),add,quantity:(id,n)=>save(n<=0?items.filter(i=>i.product_id!==id):items.map(i=>i.product_id===id?{...i,quantity:Math.min(n,20)}:i)),clear:()=>save([])}}>{children}</Context.Provider>;};