import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../../api';
import {ProductsPanel} from './ProductsPanel';

let mockRoles;
const mockError = jest.fn();
jest.mock('../../context', () => ({useApp: () => ({
  language: 'en', local: value => value?.en || '', error: mockError,
  user: {roles: mockRoles, permissions: ['shop.products.publish', 'shop.products.delete', 'shop.inventory.view', 'shop.pricing.view']},
})}));
jest.mock('../../api', () => ({api: jest.fn()}));
jest.mock('react-router-dom', () => ({useSearchParams: () => [new URLSearchParams()], Link: ({to,children,...props}) => <a href={to} {...props}>{children}</a>}));
jest.mock('../../hooks', () => ({useResourceEffect: (fn, deps) => require('react').useEffect(fn, deps)}));
jest.mock('sonner', () => ({toast: {success: jest.fn()}}));
jest.mock('./ProductEditor', () => ({ProductEditor: () => null, productTypes: []}));
jest.mock('../InlineError', () => ({InlineError: () => null}));
jest.mock('../Elements', () => ({
  Button: ({children, variant, ...props}) => <button {...props}>{children}</button>,
  Field: ({children}) => <label>{children}</label>,
  Modal: ({children}) => <div>{children}</div>,
  Badge: () => null, DateText: () => null, FormActions: () => null,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let container, root;
const get = id => container.querySelector('[data-testid="' + id + '"]');
const click = id => act(async () => { get(id).click(); });

async function show(roles) {
  mockRoles = roles;
  const items = ['a', 'b'].map(id => ({
    id, sku: 'SKU-' + id, revision: 3, product_type: 'physical', title: {en: 'Tool'}, status: 'draft', price_minor: 15900, currency: 'EUR', inventory_summary: {on_hand: 8, reserved: 2, available: 6, tracked_items: 1},
  }));
  api.mockImplementation(async path => {
    if (path.startsWith('/shop/products?')) return {items, total: 2, page: 1, page_size: 20};
    if (path === '/shop/products/bulk') return {results: [{ok: true}, {ok: false, error: {message: 'Check licence'}}]};
    return [];
  });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<ProductsPanel/>); });
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 230)); });
}
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

test('Super Admin confirms the product SKU and revision, with separate deletion safeguards', async () => {
  await show(['super_admin']);
  await click('shop-publish-a');
  expect(get('product-confirmation').textContent).toContain('SKU-a');
  expect(get('shop-action-reason')).toBeNull();
  expect(api.mock.calls.some(call => call[1] === 'POST')).toBe(false);
  await click('form-submit');
  expect(api).toHaveBeenCalledWith('/shop/products/a/action', 'POST', {
    action: 'publish', revision: 3, reason: 'Super Admin confirmed publish · shop product · v3',
  });
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 230)); });
  await click('shop-delete-a');
  expect(get('shop-delete-confirm-sku').required).toBe(true);
  expect(get('shop-action-reason').required).toBe(true);
  expect(get('shop-delete-permanent').disabled).toBe(true);
});

test('other publishers must still explain their action', async () => {
  await show(['admin']);
  await click('shop-publish-a');
  expect(get('shop-action-reason').required).toBe(true);
  expect(get('product-confirmation')).toBeNull();
});

test('partial bulk failure reports the error and closes the stale selection', async () => {
  await show(['super_admin']);
  await click('shop-select-a');
  await click('shop-select-b');
  await click('shop-bulk-publish');
  await click('form-submit');
  expect(api).toHaveBeenCalledWith('/shop/products/bulk', 'POST', expect.objectContaining({
    items: [{id: 'a', revision: 3}, {id: 'b', revision: 3}],
  }));
  expect(mockError).toHaveBeenCalledWith(expect.objectContaining({message: 'Check licence'}));
  expect(get('product-confirmation')).toBeNull();
  expect(get('shop-selection-count')).toBeNull();
});

test('product catalogue presents status, available stock, selling price and compact action menu in one row', async () => {
  await show(['admin']);
  expect(get('shop-products-table')).not.toBeNull();
  expect(get('shop-status-a').value).toBe('draft');
  expect(get('shop-availability-a').textContent).toContain('6');
  expect(get('shop-availability-a').getAttribute('href')).toBe('/workspace/shop/inventory?q=SKU-a');
  expect(get('shop-product-a').textContent).toContain('€159.00');
  expect(get('shop-menu-toggle-a')).not.toBeNull();
  expect(get('shop-edit-a')).toBeNull();
  expect(get('shop-publish-a')).not.toBeNull();
});

test('changing a product status opens the existing audited confirmation instead of writing directly', async () => {
  await show(['super_admin']);
  await act(async () => {
    const status = get('shop-status-a');
    status.value = 'published';
    status.dispatchEvent(new Event('change', {bubbles: true}));
  });
  expect(get('product-confirmation')).not.toBeNull();
  expect(api.mock.calls.some(call => call[1] === 'POST')).toBe(false);
});
