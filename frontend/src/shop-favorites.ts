import {useState} from 'react';
import {useResourceEffect} from './hooks';
import {useApp} from './context';
import {api} from './api';

/** Account-scoped favourites: never store another customer's list in localStorage. */
export function useShopFavorites(){
 const {user,error}=useApp();
 const [ids,setIds]=useState<string[]>([]);
 const [loading,setLoading]=useState(false);
 useResourceEffect(()=>{
  if(!user||!user.roles?.some((role:string)=>['customer','dealer'].includes(role))){setIds([]);return;}
  setLoading(true);
  api('/shop/favorites').then(result=>setIds(result.ids||[])).catch(error).finally(()=>setLoading(false));
 },[user?.id]);
 const toggle=async(id:string)=>{
  if(!user||!user.roles?.some((role:string)=>['customer','dealer'].includes(role)))return false;
  const wasSaved=ids.includes(id);
  const result=await api('/shop/favorites/'+encodeURIComponent(id),wasSaved?'DELETE':'PUT');
  setIds(result.ids||[]);
  return true;
 };
 return {ids,loading,toggle,signedIn:!!user&&user.roles?.some((role:string)=>['customer','dealer'].includes(role))};
}
