import React,{useState} from 'react';
import {Heart,Trash2,ArrowUpRight} from 'lucide-react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {useShopFavorites} from '../shop-favorites';
import {PageHeading,Empty,Button} from '../components/Elements';

export default function ShopFavorites(){
 const {language,local,error}=useApp();
 const {ids,toggle}=useShopFavorites();
 const [products,setProducts]=useState<any[]>([]);
 const [busy,setBusy]=useState('');
 useResourceEffect(()=>{api('/public/content/products?limit=200').then(setProducts).catch(error);},[]);
 const selected=ids.map(id=>products.find(p=>p.id===id)).filter(Boolean);
 const remove=async(id:string)=>{setBusy(id);try{await toggle(id);}catch(err){error(err);}finally{setBusy('');}};
 return <section data-testid="shop-favorites-page">
  <PageHeading title={language==='el'?'Αγαπημένα προϊόντα':'My favourite products'} subtitle={language==='el'?'Αποθηκευμένα προϊόντα από το κατάστημα RTEQ':'Saved items from the RTEQ Shop'}/>
  {selected.length?<div className="shop-products-list">{selected.map(p=><article key={p.id} data-testid={`favorite-${p.id}`}>
   {p.image&&<img src={p.image} alt={local(p.title)}/>}
   <div className="shop-product-info"><strong><Link to={'/portal/shop'+p.path}>{local(p.title)}</Link></strong><span>{p.sku||''}</span><small>{local(p.description)}</small></div>
   <div className="shop-product-actions"><Link className="btn secondary small" to={'/portal/shop'+p.path}>{language==='el'?'Προβολή':'View'}<ArrowUpRight size={15}/></Link>
   <Button variant="secondary small" disabled={busy===p.id} onClick={()=>remove(p.id)}><Trash2 size={15}/>{language==='el'?'Αφαίρεση':'Remove'}</Button></div>
  </article>)}</div>:<div className="detail-section"><Empty/><p>{language==='el'?'Αποθηκεύστε προϊόντα από το κατάστημα για να τα δείτε εδώ.':'Save products in the Shop to find them here.'}</p><Link className="btn secondary" to="/portal/shop"><Heart size={16}/>{language==='el'?'Μετάβαση στο κατάστημα':'Browse Shop'}</Link></div>}
 </section>;
}
