/** Stable, immutable reorder helper for CMS sections and nested card arrays. */
export function moveCmsItem<T>(items:readonly T[],from:number,to:number):T[]{
 if(!Number.isInteger(from)||!Number.isInteger(to)||from<0||to<0||from>=items.length||to>=items.length||from===to)return [...items];
 const next=[...items];const [item]=next.splice(from,1);next.splice(to,0,item);return next;
}
export function moveCmsById<T extends {id:string}>(items:readonly T[],from:string,to:string):T[]{
 const a=items.findIndex(item=>item.id===from),b=items.findIndex(item=>item.id===to);
 return moveCmsItem(items,a,b);
}
