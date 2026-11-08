import React,{useState} from 'react';
import {useParams} from 'react-router-dom';
import {ChevronRight,ArrowUpRight,Layers3} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PublicLink as A} from '../public-links';
import {CatalogV2,NotFound} from './PublicV2';
import '../shopfront.css';

/** Category copy comes from Shop administration, never a separate CMS product directory. */
export default function ShopCategoryLanding(){
 const {slug=''}=useParams();
 const {language,local,error}=useApp();
 const [page,setPage]=useState<any>(null),[missing,setMissing]=useState(false);
 useResourceEffect(()=>{
  setPage(null);setMissing(false);
  api('/shop/public-categories/'+encodeURIComponent(slug))
   .then(setPage)
   .catch((e:any)=>{if(e.status===404)setMissing(true);else error(e);});
 },[slug]);
 const txt=(en:string,el:string)=>language==='el'?el:en;
 if(missing)return <NotFound/>;
 if(!page)return <div className="v2-content-page shop-category-loading" data-testid="shop-category-loading">
  {txt('Loading category…','Φόρτωση κατηγορίας…')}</div>;
 const category=page.category;
 return <div className="shop-category-page" data-testid="shop-category-landing">
  <section className="shop-category-landing-hero">
   <nav aria-label={txt('Category breadcrumbs','Διαδρομή κατηγοριών')} className="shop-category-crumbs">
    <A to="/shop">{txt('Shop','Κατάστημα')}</A>
    {(page.ancestors||[]).map((parent:any)=><React.Fragment key={parent.id}>
     <ChevronRight size={15}/><A to={`/shop/category/${parent.slug}`}>{local(parent.title)}</A>
    </React.Fragment>)}
    <ChevronRight size={15}/><span aria-current="page">{local(category.title)}</span>
   </nav>
   <div className="shop-category-landing-copy">
    <div><span className="ref-eyebrow">RTEQ SHOP · {txt('CATEGORY','ΚΑΤΗΓΟΡΙΑ')}</span>
     <h1 data-testid="shop-category-title">{local(category.title)}</h1>
     <p data-testid="shop-category-description">{local(category.description)||txt('Browse workshop equipment selected for this category.','Εξερευνήστε τον εξοπλισμό συνεργείου αυτής της κατηγορίας.')}</p>
    </div>
    {category.image&&<img src={category.image} alt={local(category.title)} loading="eager"/>}
   </div>
  </section>
  {(page.children||[]).length>0&&<section className="shop-category-landing-children" data-testid="shop-category-children">
   <div className="shop-category-section-head"><Layers3 size={20}/><h2>{txt('Explore subcategories','Εξερευνήστε υποκατηγορίες')}</h2></div>
   <div className="shop-category-landing-grid">{page.children.map((child:any)=><A
    to={`/shop/category/${child.slug}`} key={child.id} className="shop-category-landing-tile"
    data-testid={`landing-subcategory-${child.id}`}>
    {child.image&&<img src={child.image} alt={local(child.title)} loading="lazy"/>}
    <div><strong>{local(child.title)}</strong><p>{local(child.description)}</p>
     {(child.children||[]).length>0&&<small>{child.children.length} {txt('subcategories','υποκατηγορίες')}</small>}</div>
    <ArrowUpRight size={18}/></A>)}</div>
  </section>}
  <CatalogV2 categoryIdOverride={category.id} hideIntro/>
 </div>;
}
