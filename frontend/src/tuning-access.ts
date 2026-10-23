const PRIVILEGED_TUNING_ROLES=new Set(['super_admin','admin','tuning_manager']);

export function isSupportOnlyTuningView(roles:string[]=[]){
 return roles.includes('customer_support')&&!roles.some(role=>PRIVILEGED_TUNING_ROLES.has(role));
}

export function filterTuningOrders<T extends {status?:string;sla_overdue?:boolean;escalation_status?:string}>(rows:T[],filter:string){
 if(filter==='all')return rows;
 if(filter==='overdue')return rows.filter(row=>row.sla_overdue===true);
 if(filter==='escalated')return rows.filter(row=>row.escalation_status==='open');
 return rows.filter(row=>row.status===filter);
}

