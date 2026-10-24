import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import PublicLayoutV2 from '../components/PublicLayoutV2';
import {LegalPage} from './PublicExpansion';

let mockLanguage = 'en';
let mockLocation = {pathname: '/', search: ''};

jest.mock('../context', () => ({useApp: () => ({
  config: {
    brand: {logo: '/brand/logo.svg', name: 'RTEQ'},
    public_nav: [],
    composition: {contact: {address: ''}, footer: {
      description: {en: 'RTEQ', el: 'RTEQ'},
      columns: [], legal_links: [], socials: [],
      newsletter_title: {en: 'Newsletter', el: 'Ενημερώσεις'},
      newsletter_text: {en: 'Updates', el: 'Ενημερώσεις'},
    }},
  },
  user: null,
  language: mockLanguage,
  setLanguage: jest.fn(),
  t: key => key,
  local: value => typeof value === 'string' ? value : value?.[mockLanguage] || value?.en || '',
  error: jest.fn(),
})}));

jest.mock('react-router-dom', () => {
  const ReactLib = jest.requireActual('react');
  return {
    Link: ({to, children, ...props}) => ReactLib.createElement('a', {href: to, ...props}, children),
    Outlet: () => null,
    useLocation: () => mockLocation,
    useNavigate: () => jest.fn(),
    useParams: () => ({}),
    useSearchParams: () => [new URLSearchParams()],
  };
});

jest.mock('../public-links', () => ({
  PublicLink: ({to, children, ...props}) => <a href={to} {...props}>{children}</a>,
  localizedPath: path => path,
}));
jest.mock('../shop-context', () => ({useCart: () => ({count: 0})}));
jest.mock('../api', () => ({api: jest.fn(), publicApi: jest.fn()}));
jest.mock('../components/Elements', () => ({Icon: () => null, Field: ({children}) => children, Button: ({children}) => children}));
jest.mock('./PublicV2', () => ({PublicSEO: () => null}));
jest.mock('../campaign-tracking', () => ({
  CAMPAIGN_CONSENT_KEY: 'consent',
  campaignReferralPayload: () => null,
  campaignSessionStartPayload: () => ({}),
  campaignSessionVisitPayload: () => ({}),
  clearCampaignSession: () => null,
  clearLegacyCampaignSession: () => null,
  newCampaignSessionId: () => 'session',
  readCampaignConsent: () => 'declined',
  readCampaignSession: () => null,
  registerCampaignSessionStart: jest.fn(),
  saveCampaignConsent: () => true,
  saveCampaignSession: () => true,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function render(element) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => { root.render(element); await Promise.resolve(); });
  return {container, root};
}

afterEach(() => {
  mockLanguage = 'en';
  mockLocation = {pathname: '/', search: ''};
  window.scrollTo = jest.fn();
});

test('footer copyright uses the current year and links to the rights page', async () => {
  window.scrollTo = jest.fn();
  const {container, root} = await render(<PublicLayoutV2/>);

  expect(container.querySelector('[data-testid="footer-copyright"]')?.textContent)
    .toBe(`© Copyright 2012 – ${new Date().getFullYear()} | All Rights Reserved`);
  expect(container.querySelector('[data-testid="rights-reserved-link"]')?.getAttribute('href'))
    .toBe('/rights-reserved');

  await act(async () => root.unmount());
  container.remove();
});

test('rights page explains RTEQ identity, marks, logo and original brand visuals', async () => {
  mockLocation = {pathname: '/rights-reserved', search: ''};
  const {container, root} = await render(<LegalPage/>);

  expect(container.textContent).toContain('RTEQ AUTOMOTIVE SOLUTIONS LTD');
  expect(container.textContent).toContain('HE 242493');
  expect(container.textContent).toContain('Trade marks and brand materials');
  expect(container.textContent).toContain('logo');
  expect(container.textContent).toContain('original photography');
  expect(container.textContent).toContain('Third-party marks');

  await act(async () => root.unmount());
  container.remove();
});
