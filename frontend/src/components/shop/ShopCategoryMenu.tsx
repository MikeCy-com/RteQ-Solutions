import React,{useState} from 'react';
import {ChevronDown,ArrowRight,X} from 'lucide-react';

type Props={categories:any[];selected:string;onSelect:(id:string)=>void;local:(value:any)=>string;language:string};
function selectedPath(nodes:any[],id:string,trail:any[]=[]):any[]{
 for(const node of nodes){
  const next=[...trail,node];
  if(node.id===id)return next;
  const found=selectedPath(node.children||[],id,next);
  if(found.length)return found;
 }
 return [];
}
function Descendants({nodes,selected,onChoose,local,language}:{nodes:any[];selected:string;onChoose:(id:string)=>void;local:(v:any)=>string;language:string}){
 return <div className="shop-mega-leaves" data-testid="shop-category-level-2">{nodes.map(node=>
  <div key={node.id} className="shop-mega-branch">
   <button type="button" data-testid={`shop-category-link-${node.id}`} aria-current={selected===node.id?'page':undefined}
    className={selected===node.id?'active':''} onClick={()=>onChoose(node.id)}>{local(node.title)}<ArrowRight size={13} aria-hidden="true"/></button>{node.slug&&<a data-testid={`shop-category-page-${node.id}`} href={`${language==='el'?'/el':''}/shop/category/${encodeURIComponent(node.slug)}`} aria-label={`View ${local(node.title)} category`}>↗</a>}
   {node.children?.length>0&&<Descendants nodes={node.children} selected={selected} onChoose={onChoose} local={local} language={language}/>}
  </div>)}</div>;
}

/** Proper EN/EL store navigation: top-level bar and expandable multi-column categories. */
export default function ShopCategoryMenu({categories,selected,onSelect,local,language}:Props){
 const txt=(en:string,el:string)=>language==='el'?el:en;
 const [expanded,setExpanded]=useState<string|null>(()=>selectedPath(categories,selected)[0]?.id||null);
 const active=categories.find(node=>node.id===expanded&&node.children?.length);
 const choose=(id:string)=>{onSelect(id);setExpanded(null);};
 return <nav className="shop-category-menu" aria-label={txt('Shop categories','Κατηγορίες καταστήματος')} data-testid="shop-category-menu" onKeyDown={e=>{if(e.key==='Escape')setExpanded(null);}}>
  <div className="shop-category-bar">
   <span className="shop-category-caption">{txt('Shop categories','Κατηγορίες καταστήματος')}</span>
   <div className="shop-category-level" data-testid="shop-category-level-0">
    <button type="button" className={!selected?'active':''} data-testid="shop-category-all"
     aria-current={!selected?'page':undefined} onClick={()=>choose('')}>{txt('All products','Όλα τα προϊόντα')}</button>
    {categories.map(node=><button type="button" key={node.id} data-testid={`shop-category-link-${node.id}`}
      className={selectedPath([node],selected).length?'active':''}
      aria-current={selected===node.id?'page':undefined}
      aria-expanded={node.children?.length?expanded===node.id:undefined}
      onClick={()=>node.children?.length?setExpanded(old=>old===node.id?null:node.id):choose(node.id)}>
      {local(node.title)}{node.children?.length>0&&<ChevronDown className="shop-category-arrow" size={16} aria-hidden="true"/>}
     </button>)}
   </div>
  </div>
  {active&&<div className="shop-mega-panel" role="group" aria-label={local(active.title)} data-testid="shop-mega-panel">
   <div className="shop-mega-panel-heading">
    <div><small>{txt('Explore the collection','Εξερευνήστε τη συλλογή')}</small><strong>{local(active.title)}</strong>{active.slug&&<a className="shop-category-page-link" data-testid={`shop-category-page-${active.id}`} href={`${language==='el'?'/el':''}/shop/category/${encodeURIComponent(active.slug)}`}>{txt('Category page','Σελίδα κατηγορίας')}</a>}</div>
    <button type="button" className="shop-mega-view-all" onClick={()=>choose(active.id)}>{txt('View all','Προβολή όλων')} {local(active.title)}<ArrowRight size={16}/></button>
    <button type="button" className="shop-mega-close" aria-label={txt('Close category menu','Κλείσιμο κατηγοριών')} onClick={()=>setExpanded(null)}><X size={18}/></button>
   </div>
   <div className="shop-mega-columns" data-testid="shop-category-level-1">
    {active.children.map((node:any)=><div className="shop-mega-column" key={node.id}>
     <button type="button" className={'shop-mega-heading '+(selected===node.id?'active':'')}
      aria-current={selected===node.id?'page':undefined}
      data-testid={`shop-category-link-${node.id}`} onClick={()=>choose(node.id)}>{local(node.title)}<ArrowRight size={15}/></button>{node.slug&&<a className="shop-category-page-link" data-testid={`shop-category-page-${node.id}`} href={`${language==='el'?'/el':''}/shop/category/${encodeURIComponent(node.slug)}`}>{txt('Category page','Σελίδα κατηγορίας')}</a>}
     {node.children?.length>0&&<Descendants nodes={node.children} selected={selected} onChoose={choose} local={local} language={language}/>}
    </div>)}
   </div>
  </div>}
 </nav>;
}
