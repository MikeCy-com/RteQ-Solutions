import React,{useEffect,useState} from 'react';
import {ChevronDown,ChevronRight,X} from 'lucide-react';

type Category={id:string;slug:string;title:any;description?:any;image?:string;children?:Category[]};
type Props={categories:Category[];selected:string;onSelect:(id:string)=>void;local:(value:any)=>string;language:string};

function activeRoot(categories:Category[],selected:string):string{
 const find=(nodes:Category[]):boolean=>nodes.some(row=>row.id===selected||find(row.children||[]));
 return categories.find(row=>row.id===selected||find(row.children||[]))?.id||'';
}

/** Clickable, keyboard-accessible mega navigation with nested landing-page links. */
export default function ShopCategoryMenu({categories,selected,onSelect,local,language}:Props){
 const [opened,setOpened]=useState<string>(()=>activeRoot(categories,selected));
 const selectedRoot=activeRoot(categories,selected);
 useEffect(()=>{if(selectedRoot)setOpened(selectedRoot);},[selectedRoot]);
 const txt=(en:string,el:string)=>language==='el'?el:en;
 const categoryUrl=(slug:string)=>(language==='el'?'/el':'')+'/shop/category/'+slug;
 const active=categories.find(row=>row.id===opened);
 const choose=(id:string)=>{onSelect(id);setOpened('');};
 return <nav className="shop-category-menu shop-mega-menu"
  data-testid="shop-category-menu" aria-label={txt('Shop categories','Κατηγορίες καταστήματος')}
  onKeyDown={e=>{if(e.key==='Escape')setOpened('');}}>
  <div className="shop-category-caption">{txt('Shop categories','Κατηγορίες καταστήματος')}</div>
  <div className="shop-mega-topline" data-testid="shop-mega-topline">
   <button type="button" className={!selected?'active':''}
    data-testid="shop-category-all" onClick={()=>choose('')}>
    {txt('All products','Όλα τα προϊόντα')}
   </button>
   {categories.map(row=><button key={row.id} type="button"
    data-testid={`shop-category-link-${row.id}`}
    className={opened===row.id||selectedRoot===row.id?'active':''}
    aria-expanded={opened===row.id}
    aria-controls={`shop-mega-panel-${row.id}`}
    onClick={()=>setOpened(current=>current===row.id?'':row.id)}>
    {local(row.title)}<ChevronDown size={15} aria-hidden="true"/>
   </button>)}
  </div>
  {active&&<div className="shop-mega-panel" id={`shop-mega-panel-${active.id}`}
    data-testid="shop-mega-panel" role="region"
    aria-label={local(active.title)}>
   <div className="shop-mega-panel-head">
    <div>
     <span>{txt('Explore category','Εξερευνήστε την κατηγορία')}</span>
     <h2>{local(active.title)}</h2>
     {local(active.description)&&<p>{local(active.description)}</p>}
    </div>
    <button type="button" className="shop-mega-close"
      aria-label={txt('Close category menu','Κλείσιμο μενού κατηγοριών')}
      onClick={()=>setOpened('')}><X size={20}/></button>
   </div>
   <div className="shop-mega-actions">
    <a className="shop-mega-explore" href={categoryUrl(active.slug)}
      data-testid={`shop-category-page-${active.id}`}>
     {txt('View category page','Σελίδα κατηγορίας')}<ChevronRight size={16}/>
    </a>
    <button type="button" onClick={()=>choose(active.id)}>
     {txt('Filter products in Shop','Φιλτράρισμα προϊόντων')}<ChevronRight size={16}/>
    </button>
   </div>
   {active.children?.length? <div className="shop-mega-columns">
    {active.children.map(child=><section key={child.id} className="shop-mega-column">
     <a href={categoryUrl(child.slug)} className="shop-mega-column-heading"
       data-testid={`shop-category-page-${child.id}`}>{local(child.title)}<ChevronRight size={15}/></a>
     {child.children?.length?
      <div className="shop-mega-subcategories">
       {child.children.map(grandchild=><a key={grandchild.id}
        href={categoryUrl(grandchild.slug)} data-testid={`shop-category-page-${grandchild.id}`}>
        {local(grandchild.title)}
       </a>)}
      </div>:null}
    </section>)}
   </div>:<p className="shop-mega-no-children">
    {txt('Explore the products in this category.','Δείτε τα προϊόντα αυτής της κατηγορίας.')}
   </p>}
  </div>}
 </nav>;
}
