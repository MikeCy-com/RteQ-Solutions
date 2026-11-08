import React from 'react';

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

/** Category levels stay visible in the dark Shop hero; subcategories are children, not peers. */
export default function ShopCategoryMenu({categories,selected,onSelect,local,language}:Props){
 const trail=selectedPath(categories,selected);
 const levels=[categories,...trail.map(row=>row.children||[]).filter(children=>children.length)];
 const txt=(en:string,el:string)=>language==='el'?el:en;
 return <nav className="shop-category-menu" aria-label={txt('Shop categories','Κατηγορίες καταστήματος')} data-testid="shop-category-menu">
  <div className="shop-category-caption">{txt('Browse categories','Περιήγηση κατηγοριών')}</div>
  {levels.map((level:any[],depth:number)=><div className="shop-category-level" key={depth} data-testid={`shop-category-level-${depth}`}>
   {depth===0&&<button type="button" className={!selected?'active':''} aria-current={!selected?'page':undefined} onClick={()=>onSelect('')}>{txt('All products','Όλα τα προϊόντα')}</button>}
   {level.map(category=><button type="button" key={category.id}
      className={(trail.some(x=>x.id===category.id)?'active ':'')+(category.children?.length?'has-children':'')}
      aria-current={selected===category.id?'page':undefined}
      data-testid={`shop-category-link-${category.id}`} onClick={()=>onSelect(category.id)}>
      {local(category.title)}{category.children?.length>0&&<span className="shop-category-arrow" aria-hidden="true">▾</span>}
    </button>)}
  </div>)}
 </nav>;
}
