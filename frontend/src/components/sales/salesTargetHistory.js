export function salesTargetHistoryUrl(month,ownerUserId='',page=1,pageSize=20){
 const query=new URLSearchParams({month,page:String(page),page_size:String(pageSize)});
 if(ownerUserId)query.set('owner_user_id',ownerUserId);
 return `/sales/targets/orders?${query.toString()}`;
}
