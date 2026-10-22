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
  .toMatchObject({canRequest:false,canReview:false,open:true});
});

test('a completed included revision can be followed by a later customer request',()=>{
 expect(customerRevisionState({state:'fulfilled',customer_revision_requests:[{status:'completed'}]}))
  .toMatchObject({canRequest:true,canReview:false,open:false});
});
