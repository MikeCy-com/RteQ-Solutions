import {remainingShipmentQuantities,safeTrackingHref,NEXT_SHIPMENT_STATES} from './shop-shipments';

test('remaining shipment quantities count shipped and exception states and ignore digital lines',()=>{
 const orderItems=[
  {product_id:'physical-1',variant_id:'red',product_type:'physical',quantity:3},
  {product_id:'digital-1',product_type:'software',quantity:1},
 ];
 const shipments=[
  {status:'in_transit',items:[{product_id:'physical-1',variant_id:'red',quantity:1}]},
  {status:'exception',items:[{product_id:'physical-1',variant_id:'red',quantity:1}]},
 ];
 expect(remainingShipmentQuantities(orderItems,shipments)).toEqual({'physical-1:red':1});
});

test('shipment status transitions are forward-only and terminal after delivery',()=>{
 expect(NEXT_SHIPMENT_STATES.shipped).toContain('in_transit');
 expect(NEXT_SHIPMENT_STATES.delivered).toEqual([]);
});

test('tracking links only allow credential-free HTTPS URLs',()=>{
 expect(safeTrackingHref('https://carrier.example/track/123')).toBe('https://carrier.example/track/123');
 expect(safeTrackingHref('http://carrier.example/track/123')).toBe('');
 expect(safeTrackingHref('https://user:pass@carrier.example/track/123')).toBe('');
});

