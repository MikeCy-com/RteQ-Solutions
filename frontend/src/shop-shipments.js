const COUNTED_SHIPMENT_STATES = new Set(['shipped', 'in_transit', 'out_for_delivery', 'delivered', 'exception']);

export const NEXT_SHIPMENT_STATES = {
  shipped: ['in_transit', 'out_for_delivery', 'delivered', 'exception'],
  in_transit: ['out_for_delivery', 'delivered', 'exception'],
  out_for_delivery: ['in_transit', 'delivered', 'exception'],
  exception: ['in_transit', 'out_for_delivery', 'delivered'],
  delivered: [],
};

export const shipmentLineKey = line => `${line.product_id || ''}:${line.variant_id || ''}`;

export function remainingShipmentQuantities(orderItems = [], shipments = []) {
  const ordered = new Map();
  for (const item of orderItems) {
    if (!['physical', 'accessory'].includes(item.product_type)) continue;
    const key = shipmentLineKey(item);
    ordered.set(key, (ordered.get(key) || 0) + Math.max(0, Number(item.quantity) || 0));
  }
  for (const shipment of shipments) {
    if (!COUNTED_SHIPMENT_STATES.has(shipment.status)) continue;
    for (const item of shipment.items || []) {
      const key = shipmentLineKey(item);
      ordered.set(key, Math.max(0, (ordered.get(key) || 0) - Math.max(0, Number(item.quantity) || 0)));
    }
  }
  return Object.fromEntries(ordered);
}

export function safeTrackingHref(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
  } catch {
    return '';
  }
}

