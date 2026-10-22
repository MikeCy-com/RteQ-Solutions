export type PosScanOutcome =
  | { type: 'add'; product: any; variantId: string | null }
  | { type: 'ambiguous' }
  | { type: 'no-exact-match' }
  | { type: 'no-results' };

export const resolvePosScanOutcome = (result: any): PosScanOutcome => {
  if (result?.scan_ambiguous) return { type: 'ambiguous' };
  if (result?.scan_match) {
    const product = (result.items || []).find((item: any) => item.product_id === result.scan_match.product_id);
    if (product) return { type: 'add', product, variantId: result.scan_match.variant_id || null };
  }
  return result?.items?.length ? { type: 'no-exact-match' } : { type: 'no-results' };
};
