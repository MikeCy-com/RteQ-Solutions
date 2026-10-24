const SHARE_SOURCE_PATTERN = /^[a-z0-9_-]{2,32}$/;

export function buildProductShareUrl(productPath, source, origin = window.location.origin) {
  if (typeof productPath !== 'string' || !productPath.startsWith('/')) {
    throw new Error('Product links must be site-relative paths.');
  }
  if (typeof source !== 'string' || !SHARE_SOURCE_PATTERN.test(source)) {
    throw new Error('Share source must be a short lowercase identifier.');
  }
  const base = new URL(origin);
  const target = new URL(productPath, base);
  if (target.origin !== base.origin) {
    throw new Error('Product links must stay on the RTEQ site.');
  }
  target.searchParams.set('utm_source', source);
  target.searchParams.set('utm_medium', 'social');
  target.searchParams.set('utm_campaign', 'product_share');
  target.searchParams.set('utm_content', target.pathname.split('/').filter(Boolean).pop() || 'product');
  return target.toString();
}

export function buildPartnerShareUrl(productPath, referralCode, origin = window.location.origin) {
  if (typeof productPath !== 'string' || !productPath.startsWith('/')) {
    throw new Error('Product links must be site-relative paths.');
  }
  const base = new URL(origin);
  const target = new URL(productPath, base);
  if (target.origin !== base.origin) {
    throw new Error('Product links must stay on the RTEQ site.');
  }
  if (referralCode && !/^[0-9a-f]{32}$/.test(referralCode)) {
    throw new Error('Affiliate referral codes must use the issued opaque format.');
  }
  target.searchParams.set('utm_source', 'partner');
  target.searchParams.set('utm_medium', 'referral');
  target.searchParams.set('utm_campaign', 'product_share');
  const slug = target.pathname.split('/').filter(Boolean).pop() || 'product';
  target.searchParams.set('utm_content', slug.replace(/[^A-Za-z0-9-]/g, '-').slice(0, 100) || 'product');
  if (referralCode) target.searchParams.set('rteq_ref', referralCode);
  return target.toString();
}
