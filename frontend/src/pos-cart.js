export function changePosCartLine(lines,lineId,delta){
 if(!Array.isArray(lines))return [];
 return lines.reduce((next,line)=>{
  if(line.id!==lineId){
   next.push({product_id:line.product_id,variant_id:line.variant_id||null,quantity:line.quantity});
   return next;
  }
  const quantity=Math.min(10000,line.quantity+delta);
  if(quantity>0)next.push({product_id:line.product_id,variant_id:line.variant_id||null,quantity});
  return next;
 },[]);
}
