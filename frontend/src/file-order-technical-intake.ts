export function hasTechnicalIntakeData(value:any){
 if(!value)return false;
 if(Object.values(value.vehicle||{}).some((item:any)=>item!==''&&item!==null&&item!==undefined))return true;
 return (value.control_units||[]).some((unit:any)=>Object.entries(unit).some(([key,item]:[string,any])=>
  key==='unit_type'?item!=='ecu':Array.isArray(item)?item.length>0:typeof item==='string'&&item.trim().length>0));
}