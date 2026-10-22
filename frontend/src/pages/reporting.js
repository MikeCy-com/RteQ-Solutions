export const reportRangeValid=(from='',to='')=>!from||!to||from<=to;

export function reportQueryString(from='',to='',customerId=''){
 const query=new URLSearchParams();
 if(from)query.set('from',from);
 if(to)query.set('to',to);
 if(customerId)query.set('customer_id',customerId);
 return query.toString();
}

export const reportExportFilename=(from='',to='')=>`rteq-customers${from?`_${from}`:''}${to?`_to_${to}`:''}.csv`;
