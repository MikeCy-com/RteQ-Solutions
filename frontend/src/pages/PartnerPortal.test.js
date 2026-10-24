import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,download} from '../api';
import PartnerPortal from './PartnerPortal';

jest.mock('../context', () => ({useApp: () => ({language: 'en', error: jest.fn()})}));
jest.mock('../api', () => ({api: jest.fn(),download: jest.fn()}));
jest.mock('react-router-dom', () => {
  const ReactLib = jest.requireActual('react');
  return {Link: ({to, children, ...props}) => ReactLib.createElement('a', {...props, href: to}, children)};
});
jest.mock('../components/Elements', () => {
  const ReactLib = jest.requireActual('react');
  return {
    Badge: ({value}) => ReactLib.createElement('span', null, value),
    Button: ({children, ...props}) => ReactLib.createElement('button', props, children),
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

function editInput(input,value){
  Object.getOwnPropertyDescriptor(input.constructor.prototype,'value').set.call(input,value);
  input.dispatchEvent(new Event('input',{bubbles:true}));
  input.dispatchEvent(new Event('change',{bubbles:true}));
}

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
      },{
        id: 'direct-order-1', order_no: 'SO-ABCD1234', source: 'sales_quote', created_at: '2026-10-23T10:00:00Z',
        currency: 'EUR', subtotal_minor: 4500, payment_status: 'not_requested', tax_status: 'pending_review',
        fulfilment_status: 'blocked_pending_tax_review', items: [{quantity: 1}],
      }]);
    }
    if (path === '/sales/partners/portal/quote-requests') return Promise.resolve([{
      id: 'request-1', request_no: 'PQR-2026-ABCD1234', status: 'responded', currency: 'EUR',
      subtotal_estimate_minor: 4700, items: [{title: 'Diagnostic tool', quantity: 1}],
      formal_quote: {reference: 'PQ-2026-12345678', title: 'Partner quote', status: 'approved',
        response_status: 'accepted', currency: 'EUR', net_subtotal_minor: 4500,
        order_status: 'pending_tax_review', tax_status: 'pending_review'},
    }]);
    if (path === '/sales/partners/portal/catalog') {
      return Promise.resolve([{
        id: 'product-1', title: {en: 'Diagnostic tool'}, description: {en: 'Approved workshop tool'},
        path: '/products/diagnostic-tool',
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
  expect(container.textContent).toContain('SO-ABCD1234');
  expect(container.textContent).toContain('pending_review');
  expect(container.textContent).toContain('PQ-2026-12345678');
  expect(container.textContent).toContain('pending_tax_review');
  expect(container.textContent).toContain('shipped');
  expect(container.textContent).toContain('125.00');
  expect(container.textContent).toContain('Approved workshop tool');
  expect(container.textContent).toContain('99.00');
  expect(container.textContent).toContain('Tax is not calculated');
  expect(container.textContent).not.toContain('Place order');
  const marketingUrl = new URL(container.querySelector('[data-testid="partner-marketing-url-product-1"]').value);
  expect(marketingUrl.pathname).toBe('/products/diagnostic-tool');
  expect(marketingUrl.searchParams.get('utm_source')).toBe('partner');
  expect(marketingUrl.searchParams.get('rteq_ref')).toBeNull();
  expect(container.querySelector('[data-testid="partner-marketing-download-product-1"]')).not.toBeNull();

  await act(async () => {
    container.querySelector('[data-testid="partner-marketing-download-product-1"]').click();
    await Promise.resolve();
  });
  expect(download).toHaveBeenCalledWith('/sales/partners/portal/catalog/product-1/asset-pack','rteq-partner-tool-1.zip');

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

test('active affiliate partners see a unique referral link and consented currency-separated results', async () => {
  api.mockImplementation((path) => {
    if (path === '/sales/partners/portal') return Promise.resolve({
      id: 'affiliate-1', organization_id: 'org-a', organization_name: 'Affiliate',
      partner_type: 'affiliate', status: 'active', approved_product_ids: [],
    });
    if (path === '/sales/partners/portal/orders') return Promise.resolve([]);
    if (path === '/sales/partners/portal/catalog') return Promise.resolve([{
      id: 'product-1', title: {en: 'Partner product'}, sku: 'PARTNER-1', path: '/products/partner-product',
      pricing: {unit_price_minor: 5000, currency: 'EUR'}, variants: [],
    }]);
    if (path === '/sales/partners/portal/referrals') return Promise.resolve({
      referral_code: '0123456789abcdef0123456789abcdef',
      referral_url: 'https://shop.example/?rteq_ref=0123456789abcdef0123456789abcdef',
      sessions: 12, page_views: 37, window_days: 30,
      currencies: [{currency: 'EUR', eligible_orders: 2, collected_minor: 24000, refunded_minor: 3000, net_collected_minor: 21000}],
    });
    return Promise.reject(new Error(`Unexpected request: ${path}`));
  });
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(<PartnerPortal/>);
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
  expect(api).toHaveBeenCalledWith('/sales/partners/portal/referrals');
  expect(container.querySelector('[data-testid="partner-referral-url"]').value).toBe('https://shop.example/?rteq_ref=0123456789abcdef0123456789abcdef');
  const marketingUrl = new URL(container.querySelector('[data-testid="partner-marketing-url-product-1"]').value);
  expect(marketingUrl.searchParams.get('rteq_ref')).toBe('0123456789abcdef0123456789abcdef');
  expect(marketingUrl.pathname).toBe('/products/partner-product');
  expect(container.querySelector('[data-testid="partner-marketing-download-product-1"]')).not.toBeNull();
  expect(container.textContent).toContain('Opted-in sessions · 30 days');
  expect(container.textContent).toContain('12');
  expect(container.textContent).toContain('210.00 EUR');
  expect(container.textContent).toContain('does not calculate commissions or payouts');
  await act(async () => root.unmount());
});

test('partner submits a multi-item quote request without creating an order', async () => {
  let submitted;
  api.mockImplementation((path, method, body) => {
    if (path === '/sales/partners/portal') return Promise.resolve({
      id: 'partner-1', organization_id: 'org-1', organization_name: 'RTEQ Partner',
      partner_type: 'reseller', status: 'active', approved_product_ids: ['product-1'],
    });
    if (path === '/sales/partners/portal/orders' || (path === '/sales/partners/portal/quote-requests' && method !== 'POST')) return Promise.resolve([]);
    if (path === '/sales/partners/portal/catalog') return Promise.resolve([{
      id: 'product-1', title: {en: 'Diagnostic tool'}, sku: 'TOOL-1',
      pricing: {unit_price_minor: 9900, currency: 'EUR'}, variants: [],
    }]);
    if (path === '/sales/partners/portal/quote-requests' && method === 'POST') {
      submitted = body;
      return Promise.resolve({id: 'request-1', request_no: 'PQR-2026-ABCD1234', status: 'submitted', currency: 'EUR', subtotal_estimate_minor: 29700, items: [{title: 'Diagnostic tool', quantity: 3}]});
    }
    return Promise.reject(new Error(`Unexpected request: ${path} ${method||''}`));
  });
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(<PartnerPortal/>);
    await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  });
  await act(async () => {
    const quantity = container.querySelector('[data-testid="partner-quote-quantity-product-1"]');
    editInput(quantity,'3');
    container.querySelector('[data-testid="partner-quote-add-product-1"]').click();
    await Promise.resolve();
  });
  expect(container.querySelector('[aria-label="Quantity Diagnostic tool"]').value).toBe('3');
  await act(async () => {
    const note = container.querySelector('[data-testid="partner-quote-request-note"]');
    editInput(note,'Please confirm workshop delivery timing.');
  });
  await act(async () => {
    container.querySelector('[data-testid="partner-quote-request-submit"]').click();
    await Promise.resolve(); await Promise.resolve();
  });
  expect(api).toHaveBeenCalledWith('/sales/partners/portal/quote-requests', 'POST', {
    items: [{product_id: 'product-1', variant_id: null, quantity: 3}],
    note: 'Please confirm workshop delivery timing.',
  });
  expect(container.textContent).toContain('PQR-2026-ABCD1234');
  expect(container.textContent).toContain('Your quote request was sent.');
  await act(async () => root.unmount());
});
