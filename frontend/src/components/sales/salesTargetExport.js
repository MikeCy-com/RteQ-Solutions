export function salesTargetExportUrl(month,ownerUserId=''){
 const query=new URLSearchParams({month});
 if(ownerUserId)query.set('owner_user_id',ownerUserId);
 return `/sales/targets.csv?${query.toString()}`;
}

export function salesTargetExportFilename(month,ownerUserId=''){
 return `rteq-sales-targets-${ownerUserId?'salesperson':'team'}-${month}.csv`;
}
