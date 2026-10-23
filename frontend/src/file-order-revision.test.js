import {customerRevisionState} from './file-order-revision';

test('customers can ask for a revision after delivery when no request is open',()=>{
 expect(customerRevisionState({state:'fulfilled'})).toMatchObject({canRequest:true,canReview:false,open:false});
});

test('pending customer requests are reviewable by staff and prevent duplicate requests',()=>{
 const state=customerRevisionState({state:'fulfilled',customer_revision_requests:[{status:'pending'}]});
 expect(state).toMatchObject({canRequest:false,canReview:true,open:true});
});

test('awaiting quote holds revisions without enabling duplicate requests or staff review',()=>{
 expect(customerRevisionState({state:'fulfilled',customer_revision_requests:[{status:'awaiting_quote'}]}))
  .toMatchObject({canRequest:false,canReview:false,canQuote:true,open:true});
});

test('issued quotes stay open for customer response and allow staff to revise the offer',()=>{
 expect(customerRevisionState({state:'fulfilled',customer_revision_requests:[{status:'quote_issued'}]}))
  .toMatchObject({canRequest:false,canReview:false,canQuote:true,open:true});
});

test('accepted quote revisions remain open while work is in progress',()=>{
 expect(customerRevisionState({state:'revision_requested',customer_revision_requests:[{status:'accepted'}]}))
  .toMatchObject({canRequest:false,canReview:false,canQuote:false,open:true});
});

test('a completed included revision can be followed by a later customer request',()=>{
 expect(customerRevisionState({state:'fulfilled',customer_revision_requests:[{status:'completed'}]}))
  .toMatchObject({canRequest:true,canReview:false,open:false});
});

test('a cancelled revision leaves the previous delivery available for a new request',()=>{
 expect(customerRevisionState({state:'fulfilled',customer_revision_requests:[{
  status:'cancelled',billing_status:'released',delivery_asset_id:'output-v1'
 }]})).toMatchObject({canRequest:true,canReview:false,open:false});
});
