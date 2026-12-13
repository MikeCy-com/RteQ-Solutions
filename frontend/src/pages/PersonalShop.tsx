import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {ArrowRight,Heart,ShoppingCart,Plus,ChevronLeft,ChevronRight,ClipboardList} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {useCart} from '../shop-context';
import {useShopFavorites} from '../shop-favorites';
import {activeProductVariants,productDisplayPriceMinor,canAddProductToCart} from '../shop-product-config';
import '../portal-commerce.css';

export function useCatalogue(enabled:boolean){
 const [query,search]=useState(''),[page,move]=useState(0),[list,setList]=useState<any>(),[failed,fail]=useState(false),[retry,reload]=useState(0);
 useResourceEffect(()=>{
  if(!enabled)return;
  let live=true;fail(false);setList(null);
  const timer=setTimeout(()=>api('/shop/portal/catalogue?page='+page+'&q='+encodeURIComponent(query)).then(data=>{
   if(live)setList(data);
  }).catch(()=>{if(live)fail(true);}),query?250:0);
  return()=>{live=false;clearTimeout(timer);};
 },[query,page,enabled,retry]);
 return {query,change:(value:string)=>{move(0);search(value);},list,page,move,failed,refresh:()=>reload(v=>v+1)};
}

export function Pager({catalogue:c}:any){
 const {language}=useApp();
 if(!c.page&&!c.list?.more)return null;
 return <div className="rq-actions">
  <button className="btn secondary small" disabled={!c.page} onClick={()=>c.move(c.page-1)}><ChevronLeft size={16}/>{language==='el'?'Πίσω':'Previous'}</button>
  <span>{c.page+1}</span><button className="btn secondary small" disabled={!c.list?.more} onClick={()=>c.move(c.page+1)}>{language==='el'?'Επόμενη':'Next'}<ChevronRight size={16}/></button>
 </div>;
}

export default function PersonalShop({overview=false,limited=false}:{overview?:boolean;limited?:boolean}){
 const {user,local,language,error}=useApp(),L=(a:string,b:string)=>language==='el'?b:a;
 const [feed,setFeed]=useState<any>(),[retry,reload]=useState(0),[failed,fail]=useState(false),[busy,setBusy]=useState(false);
 const {count,add}=useCart(),{ids,toggle}=useShopFavorites();
 const c=useCatalogue(!overview);
 useResourceEffect(()=>{
  let live=true;fail(false);setFeed(null);
  api('/shop/portal/overview').then(data=>{if(live)setFeed(data);}).catch(()=>{if(live)fail(true);});
  return()=>{live=false;};
 },[user.id,retry]);
 const reasons:Record<string,string>={
  device:L('Matches your equipment','Για τον εξοπλισμό σας'),team:L('RteQ pick','Επιλογή RteQ'),
  similar:L('Related to your cart or favourites','Σχετικά με το καλάθι ή τα αγαπημένα σας'),
  saved:L('From your favourites','Από τα αγαπημένα σας'),catalogue:L('Explore','Ανακαλύψτε')
 };
 const change=async()=>{
  if(busy)return;setBusy(true);
  try{await api('/shop/portal/preference','PUT',{personalized:!feed.personalized});reload(v=>v+1);}
  catch(err){error(err);}finally{setBusy(false);}
 };
 const cards=(list:any[])=><div className="rq-products">{list.map(p=>{
  const price=productDisplayPriceMinor(p),variants=activeProductVariants(p).length,canAdd=canAddProductToCart(p);
  const gone=p.availability?.status==='out_of_stock',saved=ids.includes(p.id);
  const detail='/portal/shop/products/'+encodeURIComponent(p.slug);
  return <article key={p.id} data-testid={'portal-product-'+p.id} className="rq-card">
   <div className="rq-photo"><Link to={detail}>{p.image?<img loading="lazy" src={p.image} alt={local(p.title)}/>:<span>RteQ</span>}</Link>
    <button aria-pressed={saved} aria-label={L('Favourite','Αγαπημένο')+' · '+local(p.title)} onClick={()=>toggle(p.id).catch(error)}><Heart size={17} fill={saved?'currentColor':'none'}/></button>
   </div>
   <div className="rq-description">
    <small>{reasons[p.reason]||local(p.brand_title)||p.brand||'RTEQ'}{p.sku?' · '+p.sku:''}</small>
    <h3><Link to={detail}>{local(p.title)}</Link></h3>
    {!overview&&<p>{local(p.description)}</p>}
    <strong>{p.purchase_mode==='purchase'&&price>0?(variants?L('From ','Από '):'')+(price/100).toLocaleString(language==='el'?'el-GR':'en-IE',{style:'currency',currency:p.currency||'EUR'}):L('Price on request','Τιμή κατόπιν αιτήματος')}</strong>
    {gone&&<small>{L('Out of stock','Εξαντλήθηκε')}</small>}
    {canAdd?<button className="btn primary small" onClick={()=>{add(p.id);toast.success(L('Added to your cart','Προστέθηκε στο καλάθι'));}}><Plus size={15}/>{L('Add to cart','Προσθήκη')}</button>:
     <Link className="btn secondary small" to={detail}>{variants?L('Choose options','Επιλογές'):L('View details','Λεπτομέρειες')}<ArrowRight size={15}/></Link>}
   </div>
  </article>;
 })}</div>;
 const [expanded,expand]=useState(false);
 const picks=feed?.products||[];
 return <section className={overview?'rq-shop rq-picks':'rq-shop'} data-testid={overview?'portal-recommendations':'portal-shop'}>
  {limited&&<><h1 data-testid="dashboard-greeting">{L('Welcome back, ','Καλώς ήρθατε, ')}{user.name.split(' ')[0]}</h1>
   {user.account_type==='business'&&<Link className="text-link" to="/portal/business/pending">{L('Review business status','Κατάσταση επιχείρησης')}</Link>}</>}
  <div className="rq-heading"><h2>{overview?L('For you','Για εσάς'):L('My shop','Το κατάστημά μου')}</h2>
   <div className="rq-actions">
    {overview&&<Link className="text-link" to="/portal/shop">{L('All products','Όλα τα προϊόντα')} <ArrowRight size={16}/></Link>}
    <Link className="btn secondary small" to="/portal/shop/cart" data-testid="portal-cart"><ShoppingCart size={16}/>{L('Cart','Καλάθι')} · {count}</Link>
   </div>
  </div>
  {!overview&&<nav className="rq-actions" aria-label={L('Shop sections','Ενότητες καταστήματος')} data-testid="portal-shop-sections"><Link className="btn secondary small" to="/portal/shop/orders"><ClipboardList size={15}/>{L('Shop orders','Παραγγελίες καταστήματος')}</Link><Link className="btn secondary small" to="/portal/shop/favorites"><Heart size={15}/>{L('Favourites','Αγαπημένα')}</Link></nav>}
  {!overview&&feed&&typeof feed.personalized==='boolean'&&<label className="rq-choice">
   <input type="checkbox" checked={feed.personalized} disabled={busy} onChange={change}/>
   {L('Personalise suggestions using my devices, cart and favourites','Προτάσεις με βάση τις συσκευές, το καλάθι και τα αγαπημένα μου')}
  </label>}
  {failed?<button className="btn secondary small" onClick={()=>reload(v=>v+1)}>{L('Retry suggestions','Επανάληψη προτάσεων')}</button>:
   overview&&!feed?<p role="status">{L('Loading…','Φόρτωση…')}</p>:
   overview&&!picks.length?<Link className="text-link" to="/portal/shop">{L('Browse tools, accessories and services','Εργαλεία, αξεσουάρ και υπηρεσίες')}</Link>:
   overview&&<>{cards(expanded?picks:picks.slice(0,3))}
    {picks.length>3&&<button type="button" className="text-link rq-more" aria-expanded={expanded} onClick={()=>expand(!expanded)}>
     {expanded?L('Show fewer','Λιγότερα'):L('Show all suggestions','Όλες οι προτάσεις')+' ('+picks.length+')'}
    </button>}</>}
  {!overview&&<>
   <input aria-label={L('Search products','Αναζήτηση προϊόντων')} type="search" maxLength={80} placeholder={L('Find a tool, service, brand or SKU','Εργαλείο, υπηρεσία, μάρκα ή SKU')} value={c.query} onChange={e=>c.change(e.target.value)}/>
   {c.failed?<button className="btn secondary" onClick={c.refresh}>{L('Retry catalogue','Επανάληψη καταλόγου')}</button>:
    !c.list?<p role="status">{L('Loading products…','Φόρτωση…')}</p>:
    c.list.products?.length?cards(c.list.products):<p>{L('No matching products','Δεν βρέθηκαν προϊόντα')}</p>}
   <Pager catalogue={c}/>
  </>}
 </section>;
}
