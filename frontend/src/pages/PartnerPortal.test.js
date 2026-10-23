import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import PartnerPortal from './PartnerPortal';

jest.mock('../context', () => ({useApp: () => ({language: 'en', error: jest.fn()})}));
jest.mock('../api', () => ({api: jest.fn()}));
jest.mock('react-router-dom', () => {
  const ReactLib = jest.requireActual('react');
  return {Link: ({to, children, ...props}) => ReactLib.createElement('a', {...props, href: to}, children)};
});
jest.mock('../components/Elements', () => {
  const ReactLib = jest.requireActual('react');
  return {
    Badge: ({value}) => ReactLib.createElement('span', null, value),
    Empty: () => ReactLib.createElement('p', null, 'No records'),
    Field: ({label, children}) => ReactLib.createElement('label', null, label, children),
    Notice: ({children}) => ReactLib.createElement('aside', null, children),
    PageHeading: ({title, action}) => ReactLib.createElement('header', null, title, action),
  };
});
jest.mock('../components/customer360/FinancePanel', () => ({
  money: (minor) => `${(minor / 100).toFixed(2)} EUR`,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

test('shows approved partner products and refreshes central price for a selected variant', async () => {
  api.mockImplementation((path) => {
    if (path === '/sales/partners/portal') {
      return Promise.resolve({
        id: 'partner-1', organization_id: 'org-1', organization_name: 'RTEQ Partner',
        partner_type: 'reseller', status: 'active', approved_product_ids: ['product-1'],
      });
    }
    if (path === '/sales/partners/portal/orders') {
      return Promise.resolve([{
        id: 'order-1', order_no: 'SO-1', created_at: '2026-10-22T10:00:00Z', currency: 'EUR',
        total_minor: 12500, payment_status: 'paid', fulfilment_status: 'shipped', items: [{quantity: 2}],
      }]);
    }
    if (path === '/sales/partners/portal/catalog') {
      return Promise.resolve([{
        id: 'product-1', title: {en: 'Diagnostic tool'}, description: {en: 'Approved workshop tool'},
        sku: 'TOOL-1', pricing: {unit_price_minor: 9900, currency: 'EUR'},
        variants: [{id: 'variant-1', sku: 'TOOL-1-A', name: 'Variant A'}],
      }]);
    }
    if (path.includes('/sales/partners/portal/catalog/product-1/price')) {
      return Promise.resolve({unit_price_minor: 10400, currency: 'EUR', tax_status: 'not_calculated', checkout_enabled: false});
    }
    return Promise.reject(new Error(`Unexpected request: ${path}`));
  });

  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(<PartnerPortal/>);
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });

  expect(container.textContent).toContain('Diagnostic tool');
  expect(container.textContent).toContain('SO-1');
  expect(container.textContent).toContain('shipped');
  expect(container.textContent).toContain('125.00');
  expect(container.textContent).toContain('Approved workshop tool');
  expect(container.textContent).toContain('99.00');
  expect(container.textContent).toContain('Tax is not calculated');
  expect(container.textContent).not.toContain('Place order');

  const selector = container.querySelector('[data-testid="partner-product-variant-product-1"]');
  await act(async () => {
    selector.value = 'variant-1';
    selector.dispatchEvent(new Event('change', {bubbles: true}));
    await Promise.resolve();
    await Promise.resolve();
  });

  expect(container.textContent).toContain('104.00');
  expect(api).toHaveBeenCalledWith('/sales/partners/portal/catalog/product-1/price?variant_id=variant-1');
  expect(api).toHaveBeenCalledWith('/sales/partners/portal/orders');
  await act(async () => root.unmount());
});
