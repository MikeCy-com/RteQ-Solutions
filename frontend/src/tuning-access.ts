const PRIVILEGED_TUNING_ROLES=new Set(['super_admin','admin','tuning_manager']);

export function isSupportOnlyTuningView(roles:string[]=[]){
 return roles.includes('customer_support')&&!roles.some(role=>PRIVILEGED_TUNING_ROLES.has(role));
}

export function filterTuningOrders<T extends {status?:string}>(rows:T[],filter:string){
 return filter==='all'?rows:rows.filter(row=>row.status===filter);
}
