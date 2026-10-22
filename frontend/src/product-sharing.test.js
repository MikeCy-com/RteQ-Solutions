import {buildProductShareUrl} from './product-sharing';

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
});
