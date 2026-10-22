import { addCartItem, cartItemKey, normalizeCartItems, setCartItemQuantity } from './shop-cart';

test('cart identity keeps product configurations separate and preserves legacy base items', () => {
  const items = normalizeCartItems([
    { product_id: 'tool-1', quantity: 2 },
    { product_id: 'tool-1', variant_id: 'blue', quantity: 1 },
    { product_id: 'tool-1', variant_id: 'blue', quantity: 2 },
  ]);

  expect(items).toEqual([
    { product_id: 'tool-1', quantity: 2 },
    { product_id: 'tool-1', variant_id: 'blue', quantity: 3 },
  ]);
  expect(cartItemKey('tool-1', undefined)).not.toBe(cartItemKey('tool-1', 'blue'));
});

test('adding increments only the matching product and variant pair', () => {
  const base = addCartItem([], 'tool-1');
  const blue = addCartItem(base, 'tool-1', 'blue');
  const blueAgain = addCartItem(blue, 'tool-1', 'blue');
  const red = addCartItem(blueAgain, 'tool-1', 'red');

  expect(red).toEqual([
    { product_id: 'tool-1', quantity: 1 },
    { product_id: 'tool-1', variant_id: 'blue', quantity: 2 },
    { product_id: 'tool-1', variant_id: 'red', quantity: 1 },
  ]);
});

test('quantity changes and removal affect only the selected configuration', () => {
  const items = [
    { product_id: 'tool-1', variant_id: 'blue', quantity: 2 },
    { product_id: 'tool-1', variant_id: 'red', quantity: 3 },
  ];

  expect(setCartItemQuantity(items, 'tool-1', 1, 'blue')).toEqual([
    { product_id: 'tool-1', variant_id: 'blue', quantity: 1 },
    { product_id: 'tool-1', variant_id: 'red', quantity: 3 },
  ]);
  expect(setCartItemQuantity(items, 'tool-1', 0, 'blue')).toEqual([
    { product_id: 'tool-1', variant_id: 'red', quantity: 3 },
  ]);
});

test('restored quantities and new cart lines stay within checkout limits', () => {
  expect(normalizeCartItems([
    { product_id: 'too-many', quantity: 21 },
    { product_id: 'valid', variant_id: 7, quantity: 1 },
  ])).toEqual([]);

  const twenty = [{ product_id: 'tool-1', variant_id: 'blue', quantity: 20 }];
  expect(addCartItem(twenty, 'tool-1', 'blue')).toBe(twenty);
  expect(setCartItemQuantity(twenty, 'tool-1', 40, 'blue')[0].quantity).toBe(20);
});
