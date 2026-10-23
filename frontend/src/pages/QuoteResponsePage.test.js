import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {publicApi} from '../api';
import QuoteResponsePage from './QuoteResponsePage';

jest.mock('../api', () => ({publicApi: jest.fn()}));
jest.mock('../context', () => ({useApp: () => ({language: 'en'})}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const quote = {
  title: 'Workshop equipment proposal',
  company_name: 'Example Ltd',
  version: 2,
  valid_until: '2026-11-30',
  currency: 'EUR',
  lines: [{title: 'Workshop tool', quantity: 2, unit_price_minor: 12000, subtotal_minor: 24000}],
  subtotal_minor: 24000,
  discount_minor: 0,
  net_subtotal_minor: 24000,
  tax_status: 'pending_review',
  alternatives: [],
};

beforeEach(() => {
  jest.clearAllMocks();
  window.history.replaceState(null, '', '/quote-response#token=one-time-secret-token-12345678901234567890');
  publicApi.mockResolvedValueOnce(quote).mockResolvedValueOnce({recorded: true, response: 'accepted', order_created: true});
});

test('customer must acknowledge pending tax before accepting and submits the one-time token in the request body', async () => {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  const flush = () => new Promise(resolve => setTimeout(resolve, 0));
  await act(async () => { root.render(<QuoteResponsePage/>); await flush(); });

  expect(container.textContent).toContain('Workshop equipment proposal');
  expect(container.textContent).toContain('Prices are before VAT');
  const accept = container.querySelector('[data-testid="quote-response-accept"]');
  const acknowledgement = container.querySelector('[data-testid="quote-response-tax-ack"]');
  expect(accept.disabled).toBe(true);

  await act(async () => { acknowledgement.click(); });
  expect(accept.disabled).toBe(false);
  await act(async () => { accept.click(); await flush(); });

  expect(container.querySelector('[data-testid="quote-response-complete"]')).not.toBeNull();
  expect(container.textContent).toContain('Accepted order recorded');
  expect(container.textContent).toContain('No payment has been requested');
  expect(publicApi).toHaveBeenNthCalledWith(1, '/sales/quotes/public/view', 'POST', {
    token: 'one-time-secret-token-12345678901234567890',
  });
  expect(publicApi).toHaveBeenNthCalledWith(2, '/sales/quotes/public/respond', 'POST', {
    token: 'one-time-secret-token-12345678901234567890',
    decision: 'accept',
    selected_option_id: 'main',
    acknowledges_tax_pending: true,
    message: '',
  });
  expect(window.location.hash).toBe('');
  await act(async () => { root.unmount(); });
  container.remove();
});

test('customer must choose an offered alternative and the selected package is sent with acceptance', async () => {
  const premiumQuote = {
    ...quote,
    alternatives: [{
      id: 'option-premium',
      title: 'Premium option',
      lines: [{title: 'Premium tool', quantity: 1, unit_price_minor: 45000, subtotal_minor: 45000}],
      subtotal_minor: 45000,
      discount_minor: 0,
      net_subtotal_minor: 45000,
    }],
  };
  publicApi.mockReset();
  publicApi.mockResolvedValueOnce(premiumQuote).mockResolvedValueOnce({recorded: true, response: 'accepted', order_created: true});
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  const flush = () => new Promise(resolve => setTimeout(resolve, 0));
  await act(async () => { root.render(<QuoteResponsePage/>); await flush(); });

  const accept = container.querySelector('[data-testid="quote-response-accept"]');
  const acknowledgement = container.querySelector('[data-testid="quote-response-tax-ack"]');
  expect(container.textContent).toContain('Choose one package');
  expect(accept.disabled).toBe(true);
  await act(async () => { acknowledgement.click(); });
  expect(accept.disabled).toBe(true);
  await act(async () => { container.querySelector('[data-testid="quote-response-package-option-premium"]').click(); });
  expect(accept.disabled).toBe(false);
  await act(async () => { accept.click(); await flush(); });

  expect(publicApi).toHaveBeenNthCalledWith(2, '/sales/quotes/public/respond', 'POST', {
    token: 'one-time-secret-token-12345678901234567890',
    decision: 'accept',
    selected_option_id: 'option-premium',
    acknowledges_tax_pending: true,
    message: '',
  });
  expect(container.textContent).toContain('Accepted package: Premium option');
  await act(async () => { root.unmount(); });
  container.remove();
});
