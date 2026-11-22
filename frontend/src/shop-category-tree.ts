/** Shared Shop admin category hierarchy; prevents flat parent/child presentation. */
export function categoryRows(rows:any[],local:(title:any)=>string){
 const indexed=new Map(rows.map(row=>[row.id,row]));
 const groups=new Map<string,any[]>();
 for(const row of rows){
  const parent=row.parent_id&&indexed.has(row.parent_id)?row.parent_id:'';
  groups.set(parent,[...(groups.get(parent)||[]),row]);
 }
 for(const group of groups.values())group.sort((a,b)=>(a.order||0)-(b.order||0)||local(a.title).localeCompare(local(b.title)));
 const out:any[]=[],seen=new Set<string>();
 function walk(parent:string,depth:number,path:string[],trail:Set<string>){
  for(const row of groups.get(parent)||[]){
   if(trail.has(row.id)||seen.has(row.id))continue;
   seen.add(row.id);
   const next=[...path,local(row.title)];
   out.push({...row,depth,path:next.join(' / ')});
   walk(row.id,depth+1,next,new Set([...trail,row.id]));
  }
 }
 walk('',0,[],new Set());
 for(const row of rows)if(!seen.has(row.id)){out.push({...row,depth:0,path:local(row.title)});seen.add(row.id);walk(row.id,1,[local(row.title)],new Set([row.id]));}
 return out;
}
export function categoryDescendantIds(rows:any[],id:string){
 const descendants=new Set<string>([id]);
 let changed=true;
 while(changed){
  changed=false;
  for(const row of rows)if(row.parent_id&&descendants.has(row.parent_id)&&!descendants.has(row.id)){descendants.add(row.id);changed=true;}
 }
 return descendants;
}

/** Build a safe sibling-only permutation with current revision checks for the API. */
export function reorderCategorySiblings(rows:any[],sourceId:string,targetId:string,local:(title:any)=>string){
 const source=rows.find(row=>row.id===sourceId),target=rows.find(row=>row.id===targetId);
 if(!source||!target||sourceId===targetId||(source.parent_id||null)!==(target.parent_id||null))return null;
 const siblings=categoryRows(rows,local).filter(row=>(row.parent_id||null)===(source.parent_id||null));
 const ids=siblings.map(row=>row.id),from=ids.indexOf(sourceId),to=ids.indexOf(targetId);
 if(from<0||to<0)return null;
 const [moving]=ids.splice(from,1);ids.splice(to,0,moving);
 const sourceById=new Map(siblings.map(row=>[row.id,row]));
 return {parent_id:source.parent_id||null,items:ids.map(id=>({id,revision:sourceById.get(id)?.revision||1}))};
}

/** Leave a category landing page without keeping its enforced category filter. */
export function shopCategoryFilterDestination(language:string,search:URLSearchParams,categoryId=''){
 const next=new URLSearchParams(search);
 next.delete('category_id');
 if(categoryId)next.set('category_id',categoryId);
 const query=next.toString();
 return (language==='el'?'/el/shop':'/shop')+(query?'?'+query:'');
}
