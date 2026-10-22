import {
  activeProductVariants,
  canAddProductToCart,
  productDisplayPriceMinor,
  selectedProductVariant,
} from './shop-product-config';

const product = {
  purchase_mode: 'purchase',
  price_minor: 0,
  variants: [
    { id: 'blue', sku: 'TOOL-BLUE', price_minor: 12000, status: 'active' },
    { id: 'red', sku: 'TOOL-RED', price_minor: 15000, status: 'active' },
    { id: 'old', sku: 'TOOL-OLD', price_minor: 10000, status: 'archived' },
  ],
};

test('variant products require an active, priced, available selection', () => {
  expect(canAddProductToCart(product)).toBe(false);
  expect(canAddProductToCart(product, 'old')).toBe(false);
  expect(canAddProductToCart(product, 'blue')).toBe(true);
  expect(canAddProductToCart({
    ...product,
    variants: [{ ...product.variants[0], availability: { tracked: true, status: 'out_of_stock' } }],
  }, 'blue')).toBe(false);
});

test('variant pages show the selected price or a from-price and ignore archived variants', () => {
  expect(activeProductVariants(product).map(variant => variant.id)).toEqual(['blue', 'red']);
  expect(selectedProductVariant(product, 'red')).toEqual(product.variants[1]);
  expect(productDisplayPriceMinor(product)).toBe(12000);
  expect(productDisplayPriceMinor(product, product.variants[1])).toBe(15000);
});

test('non-variant product purchase and availability behavior stays unchanged', () => {
  expect(canAddProductToCart({ purchase_mode: 'purchase', price_minor: 5000 })).toBe(true);
  expect(canAddProductToCart({ purchase_mode: 'purchase', price_minor: 0 })).toBe(false);
  expect(canAddProductToCart({
    purchase_mode: 'purchase', price_minor: 5000, availability: { tracked: true, status: 'out_of_stock' },
  })).toBe(false);
  expect(canAddProductToCart({ purchase_mode: 'enquiry', price_minor: 5000 })).toBe(false);
});
