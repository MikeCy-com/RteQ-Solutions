import {buildPartnerShareUrl,buildProductShareUrl} from './product-sharing';

describe('product sharing links',()=>{
 test('adds channel campaign tags and preserves product variants',()=>{
  const url=new URL(buildProductShareUrl('/products/phoenix?variant=regional#specifications','whatsapp','https://rteq.example'));
  expect(url.origin).toBe('https://rteq.example');
  expect(url.pathname).toBe('/products/phoenix');
  expect(url.searchParams.get('variant')).toBe('regional');
  expect(url.searchParams.get('utm_source')).toBe('whatsapp');
  expect(url.searchParams.get('utm_medium')).toBe('social');
  expect(url.searchParams.get('utm_campaign')).toBe('product_share');
  expect(url.searchParams.get('utm_content')).toBe('phoenix');
  expect(url.hash).toBe('#specifications');
 });

 test('rejects external product paths and malformed share sources',()=>{
  expect(()=>buildProductShareUrl('//outside.example/path','facebook','https://rteq.example')).toThrow();
  expect(()=>buildProductShareUrl('/products/phoenix','Facebook','https://rteq.example')).toThrow();
 });

 test('builds partner product links with consent-gated affiliate referral attribution',()=>{
  const code='0123456789abcdef0123456789abcdef';
  const url=new URL(buildPartnerShareUrl('/products/diagnostic-tool?variant=blue','','https://rteq.example'));
  expect(url.searchParams.get('utm_source')).toBe('partner');
  expect(url.searchParams.get('utm_medium')).toBe('referral');
  expect(url.searchParams.get('utm_campaign')).toBe('product_share');
  expect(url.searchParams.get('utm_content')).toBe('diagnostic-tool');
  expect(url.searchParams.get('variant')).toBe('blue');
  expect(url.searchParams.get('rteq_ref')).toBeNull();
  const affiliate=new URL(buildPartnerShareUrl('/products/diagnostic-tool',code,'https://rteq.example'));
  expect(affiliate.searchParams.get('rteq_ref')).toBe(code);
  expect(()=>buildPartnerShareUrl('//outside.example/product',code,'https://rteq.example')).toThrow();
  expect(()=>buildPartnerShareUrl('/products/diagnostic-tool','customer@example.com','https://rteq.example')).toThrow();
 });
});
