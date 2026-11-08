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
