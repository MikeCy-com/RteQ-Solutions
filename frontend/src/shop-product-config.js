export const activeProductVariants = product =>
  (product?.variants || []).filter(variant => (variant.status || 'active') === 'active');

/** @param {any} product @param {string | null | undefined} variantId @returns {any | null} */
export const selectedProductVariant = (product, variantId) =>
  activeProductVariants(product).find(variant => variant.id === variantId) || null;

export const productDisplayPriceMinor = (product, selectedVariant = null) => {
  const variants = activeProductVariants(product);
  if (variants.length) {
    if (selectedVariant) return selectedVariant.price_minor || 0;
    const prices = variants.map(variant => variant.price_minor || 0).filter(price => price > 0);
    return prices.length ? Math.min(...prices) : 0;
  }
  return product?.price_minor || 0;
};

/** @param {any} product @param {string | null | undefined} selectedVariantId @returns {boolean} */
export const canAddProductToCart = (product, selectedVariantId = null) => {
  if (product?.purchase_mode !== 'purchase') return false;
  const variants = activeProductVariants(product);
  if (variants.length) {
    const variant = selectedProductVariant(product, selectedVariantId);
    return !!variant && variant.price_minor > 0 &&
      !(variant.availability?.tracked && variant.availability.status === 'out_of_stock');
  }
  return product.price_minor > 0 &&
    !(product.availability?.tracked && product.availability.status === 'out_of_stock');
};
