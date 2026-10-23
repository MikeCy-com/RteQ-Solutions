export function customerRevisionState(item={}){
 const requests=Array.isArray(item.customer_revision_requests)?item.customer_revision_requests:[];
 const latest=requests.at(-1)||null;
 const open=!!latest&&['pending','approved','awaiting_quote','quote_issued','accepted'].includes(latest.status);
 return {latest,open,canRequest:item.state==='fulfilled'&&!open,canReview:latest?.status==='pending',
  canQuote:['awaiting_quote','quote_issued'].includes(latest?.status)};
}
