import {notificationDestination} from './StaffEventBell';

test.each([
 [{id:'n1',kind:'customer.registration_requested',entity_id:'new-id'},
  '/workspace/registrations?review=new-id'],
 [{id:'n-match',kind:'customer.registration_match',entity_id:'match-id'},
  '/workspace/registrations?matches=1&match=match-id'],
 [{id:'n-verified',kind:'customer.registration_match_verified',entity_id:'match-id'},
  '/workspace/registrations?matches=1&match=match-id'],
 [{id:'n2',kind:'shop.order_paid',entity_id:'order-id'},
  '/workspace/shop/orders?order=order-id'],
 [{id:'n3',kind:'website_chat.message',entity_id:'chat-id'},
  '/workspace/messages?tab=live&chat=chat-id'],
 [{id:'n4',kind:'support.customer_reply',entity_id:'ticket-id'},
  '/workspace/support/ticket-id'],
 [{id:'n5',kind:'file_order.revision',entity_id:'file-id'},
  '/workspace/files/file-id'],
 [{id:'n6',kind:'customer_note_mention',entity_id:'note-id',customer_id:'customer-id'},
  '/workspace/customers/customer-id?section=notes&note=note-id'],
 [{id:'n7',kind:'customer.updated',entity_id:'customer-id'},
  '/workspace/customers/customer-id'],
 [{id:'n8',kind:'licenses.expiring',entity_id:'lic-id',customer_id:'customer-id'},
  '/workspace/customers/customer-id?section=licenses'],
 [{id:'n9',kind:'unknown.new_event',entity_id:'entity-id'},
  '/workspace/notifications?event=n9'],
])('clicking specific event %p opens %s rather than Dashboard',(row,expected)=>{
 expect(notificationDestination(row)).toBe(expected);
 expect(notificationDestination(row)).not.toBe('/workspace');
});

test('unresolved notification without entity ID retains exact recipient-scoped event context',()=>{
 expect(notificationDestination({id:'event-123',kind:'shop.order_paid',entity_id:null}))
  .toBe('/workspace/notifications?event=event-123');
});
