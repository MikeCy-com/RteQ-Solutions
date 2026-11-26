jest.mock('react-router-dom',()=>({useNavigate:jest.fn()}));
jest.mock('../context',()=>({useApp:jest.fn()}));
import {notificationDestination} from './StaffEventBell';
test.each([
 [{id:'event',kind:'event_registration.created',entity_id:'registration-id'},'/workspace/appointments?registration=registration-id'],
 [{id:'n1',kind:'registration.requested',entity_id:'new-id'},'/workspace/registrations/new-id'],
 [{id:'n2',kind:'shop.order_paid',entity_id:'order-id'},'/workspace/shop/orders?order=order-id'],
 [{id:'n3',kind:'website_chat.message',entity_id:'chat-id'},'/workspace/messages?tab=live&chat=chat-id'],
 [{id:'n4',kind:'support.customer_reply',entity_id:'ticket-id'},'/workspace/support/ticket-id'],
 [{id:'n5',kind:'file_order.revision',entity_id:'file-id'},'/workspace/files/file-id'],
 [{id:'n6',kind:'remote.requested',entity_id:'remote-id'},'/workspace/remote?request=remote-id'],
 [{id:'n9',kind:'unknown.new_event',entity_id:'entity-id'},'/workspace/notifications?event=n9']
])('opens the exact event %p', (row,expected)=>expect(notificationDestination(row)).toBe(expected));
