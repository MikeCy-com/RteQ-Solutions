const MAX_CART_LINES = 30;
const MAX_QUANTITY = 20;

const normalizedVariantId = value => typeof value === 'string' && value.length ? value : undefined;

export const cartItemKey = (productId, variantId) =>
  `${encodeURIComponent(productId)}::${encodeURIComponent(normalizedVariantId(variantId) || '')}`;

export const normalizeCartItems = value => {
  if (!Array.isArray(value)) return [];
  const rows = [];
  const positions = new Map();

  for (const item of value) {
    if (!item || typeof item.product_id !== 'string' || !item.product_id ||
        !Number.isInteger(item.quantity) || item.quantity < 1 || item.quantity > MAX_QUANTITY ||
        (item.variant_id !== undefined && item.variant_id !== null && typeof item.variant_id !== 'string')) continue;

    const variantId = normalizedVariantId(item.variant_id);
    const key = cartItemKey(item.product_id, variantId);
    const existing = positions.get(key);
    if (existing !== undefined) {
      rows[existing] = { ...rows[existing], quantity: Math.min(rows[existing].quantity + item.quantity, MAX_QUANTITY) };
    } else if (rows.length < MAX_CART_LINES) {
      positions.set(key, rows.length);
      rows.push({ product_id: item.product_id, ...(variantId ? { variant_id: variantId } : {}), quantity: item.quantity });
    }
  }

  return rows;
};

export const addCartItem = (items, productId, variantId) => {
  if (typeof productId !== 'string' || !productId) return items;
  const key = cartItemKey(productId, variantId);
  const index = items.findIndex(item => cartItemKey(item.product_id, item.variant_id) === key);
  if (index >= 0) {
    if (items[index].quantity >= MAX_QUANTITY) return items;
    return items.map((item, current) => current === index ? { ...item, quantity: item.quantity + 1 } : item);
  }
  if (items.length >= MAX_CART_LINES) return items;
  const variant = normalizedVariantId(variantId);
  return [...items, { product_id: productId, ...(variant ? { variant_id: variant } : {}), quantity: 1 }];
};

export const setCartItemQuantity = (items, productId, quantity, variantId) => {
  const key = cartItemKey(productId, variantId);
  if (quantity <= 0) return items.filter(item => cartItemKey(item.product_id, item.variant_id) !== key);
  const nextQuantity = Math.min(Math.trunc(quantity), MAX_QUANTITY);
  return items.map(item => cartItemKey(item.product_id, item.variant_id) === key ? { ...item, quantity: nextQuantity } : item);
};
