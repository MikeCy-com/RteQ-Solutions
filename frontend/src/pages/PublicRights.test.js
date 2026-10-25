import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import PublicLayoutV2 from '../components/PublicLayoutV2';
import {ContactLandingPage, EventDetailPage, EventsPage, LegalPage, PartnerCentresPage, ServiceDetailPage, TrainingPage} from './PublicExpansion';

let mockLanguage = 'en';
let mockLocation = {pathname: '/', search: ''};
let mockParams = {};
let mockStaticPages = {};
let mockModulePages = {};
let mockContactMethods = [];
let mockCategories = [{id:'cars',name:{en:'Cars'},summary:{en:'Vehicle support.'},details:[],image:'/brand/cars.jpg',icon:'car',enabled:true}];

jest.mock('../context', () => ({useApp: () => ({
  config: {
    brand: {logo: '/brand/logo.svg', name: 'RTEQ'},
    categories: mockCategories,
    public_nav: [],
    composition: {contact: {address: ''}, static_pages: {...mockStaticPages, contact:{contact_methods:mockContactMethods}}, module_pages: mockModulePages, footer: {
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
    useParams: () => mockParams,
    useSearchParams: () => [new URLSearchParams()],
  };
});

jest.mock('../public-links', () => ({
  PublicLink: ({to, children, ...props}) => <a href={to} {...props}>{children}</a>,
  localizedPath: path => path,
}));
jest.mock('../shop-context', () => ({useCart: () => ({count: 0})}));
jest.mock('../api', () => ({api: jest.fn(), publicApi: jest.fn()}));
jest.mock('../hooks', () => ({useResourceEffect: (effect, deps) => require('react').useEffect(effect, deps)}));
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
  mockParams = {};
  mockStaticPages = {};
  mockModulePages = {};
  mockContactMethods = [];
  mockCategories = [{id:'cars',name:{en:'Cars'},summary:{en:'Vehicle support.'},details:[],image:'/brand/cars.jpg',icon:'car',enabled:true}];
  api.mockReset();
  window.scrollTo = jest.fn();
  jest.useRealTimers();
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

test('footer copyright updates at the calendar year change while the page remains open', async () => {
  jest.useFakeTimers();
  jest.setSystemTime(new Date(2026, 11, 31, 23, 59, 30));
  const {container, root} = await render(<PublicLayoutV2/>);

  expect(container.querySelector('[data-testid="footer-copyright"]')?.textContent)
    .toBe('© Copyright 2012 – 2026 | All Rights Reserved');

  await act(async () => { jest.advanceTimersByTime(60_000); });
  expect(container.querySelector('[data-testid="footer-copyright"]')?.textContent)
    .toBe('© Copyright 2012 – 2027 | All Rights Reserved');

  await act(async () => root.unmount());
  container.remove();
});

test('Website CMS overrides the actual static page heading, intro and hero image', async () => {
  mockParams = {serviceSlug:'cars'};
  mockStaticPages = {'service-cars': {
    title: {en: 'Cars page update'}, description: {en: 'New vehicle information.'}, hero_image:'/media/cars-update.jpg', hero_image_alt:{en:'Updated cars'}, sections: [],
  }};
  const {container, root} = await render(<ServiceDetailPage/>);

  expect(container.querySelector('h1')?.textContent).toBe('Cars page update');
  expect(container.textContent).toContain('New vehicle information.');
  expect(container.querySelector('.expansion-hero-image img')?.getAttribute('src')).toBe('/media/cars-update.jpg');
  expect(container.querySelector('.expansion-hero-image img')?.getAttribute('alt')).toBe('Updated cars');

  await act(async () => root.unmount());
  container.remove();
});

test.each(['/training', '/events', '/partner-centres'])('dedicated CMS route %s does not load duplicate Website Pages content', async path => {
  mockLocation = {pathname: path, search: ''};
  mockStaticPages = {[path.slice(1)]: {
    title: {en: 'Duplicate route content'}, description: {en: 'This page has its own CMS editor.'}, sections: [],
  }};
  const {container, root} = await render(<PublicLayoutV2/>);

  expect(container.querySelector('[data-testid^="static-page-content-"]')).toBeNull();
  expect(container.textContent).not.toContain('Duplicate route content');

  await act(async () => root.unmount());
  container.remove();
});

test.each([
  ['/training', 'training', <TrainingPage/>],
  ['/events', 'events', <EventsPage/>],
  ['/partner-centres', 'partner_centres', <PartnerCentresPage/>],
])('standalone %s page renders its dedicated CMS landing content', async (path, pageKey, component) => {
  mockLocation = {pathname: path, search: ''};
  mockModulePages = {[pageKey]: {
    title: {en: 'CMS landing title', el: 'Τίτλος CMS'},
    description: {en: 'CMS landing introduction', el: 'Εισαγωγή CMS'},
    sections: [{id: 'extra-info', kind: 'text', title: {en: 'Extra information'}, body: {en: 'Additional standalone content.'}}],
  }};
  api.mockResolvedValue([]);
  const {container, root} = await render(component);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(container.textContent).toContain('CMS landing title');
  expect(container.textContent).toContain('CMS landing introduction');
  expect(container.querySelector('[data-testid="public-page-section-extra-info"]')?.textContent)
    .toContain('Additional standalone content.');

  await act(async () => root.unmount());
  container.remove();
});

test('contact details come from Website CMS and the old service quick links are gone', async () => {
  mockContactMethods = [
    {kind:'phone',label:{en:'Sales phone'},value:{en:'+357 22 000 111'},details:{en:'Weekdays'}} ,
    {kind:'address',label:{en:'Office'},value:{en:'12 Workshop Road, Limassol'}},
  ];
  const {container, root} = await render(<ContactLandingPage/>);

  expect(container.querySelector('.contact-quick-links')).toBeNull();
  expect(container.querySelector('a[href="tel:+35722000111"]')).not.toBeNull();
  expect(container.textContent).toContain('12 Workshop Road, Limassol');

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

test('events page lists published events and links to the event detail page', async () => {
  api.mockResolvedValue([{
    id: 'event-1', slug: 'motor-show', title: {en: 'RTEQ Motor Show', el: 'Έκθεση RTEQ'},
    description: {en: 'Meet the RTEQ team.', el: 'Γνωρίστε την ομάδα RTEQ.'},
    venue: {en: 'Peyia', el: 'Πέγεια'}, event_status: 'scheduled',
    event_starts_at: '2027-06-15T09:00:00Z', event_ends_at: '2027-06-15T16:00:00Z',
  }]);
  const {container, root} = await render(<EventsPage/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(api).toHaveBeenCalledWith('/public/content/events?limit=100');
  expect(container.textContent).toContain('RTEQ Motor Show');
  expect(container.textContent).toContain('Meet the RTEQ team.');
  expect(container.querySelector('a[href="/events/motor-show"]')).not.toBeNull();

  await act(async () => root.unmount());
  container.remove();
});

test('past events are listed newest first', async () => {
  api.mockResolvedValue([
    {id: 'past-2023', slug: 'seminar-2023', title: {en: 'Seminar 2023'}, description: {en: 'Past event.'}, venue: {en: 'Nicosia'}, event_status: 'completed', event_starts_at: '2023-04-15T09:00:00Z', event_ends_at: '2023-04-15T17:00:00Z'},
    {id: 'past-2024', slug: 'show-2024', title: {en: 'Show 2024'}, description: {en: 'Past event.'}, venue: {en: 'Peyia'}, event_status: 'completed', event_starts_at: '2024-05-12T09:00:00Z', event_ends_at: '2024-05-12T17:00:00Z'},
  ]);
  const {container, root} = await render(<EventsPage/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(container.textContent.indexOf('Show 2024')).toBeLessThan(container.textContent.indexOf('Seminar 2023'));

  await act(async () => root.unmount());
  container.remove();
});
test('event detail page shows its event facts and scheduled registration link', async () => {
  mockParams = {slug: 'motor-show'};
  api.mockResolvedValue({
    id: 'event-1', slug: 'motor-show', title: {en: 'RTEQ Motor Show'},
    description: {en: 'A workshop technology showcase.'}, body: {en: 'Join our team in Peyia.'},
    sections: [{id:'event-details',kind:'feature_grid',title:{en:'What to expect'},features:[{title:{en:'Live demos'},description:{en:'See the tools in action.'}}]}],
    venue: {en: 'Peyia'}, event_organizer: {en: 'RTEQ'}, event_status: 'scheduled',
    event_starts_at: '2027-06-15T09:00:00Z', registration_url: 'https://events.example/register',
  });
  const {container, root} = await render(<EventDetailPage/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(api).toHaveBeenCalledWith('/public/content/events/motor-show');
  expect(container.textContent).toContain('A workshop technology showcase.');
  expect(container.textContent).toContain('Join our team in Peyia.');
  expect(container.textContent).toContain('See the tools in action.');
  expect(container.querySelector('a[href="https://events.example/register"]')?.textContent).toContain('Register for this event');

  await act(async () => root.unmount());
  container.remove();
});

test('Google map fallback and partner details show the selected centre', async () => {
  api.mockResolvedValue([{
    id: 'centre-1', name: {en: 'Nicosia Diagnostic Centre'}, city: {en: 'Nicosia'},
    address: {en: '12 Workshop Road'}, description: {en: 'Automotive diagnostics and ECU support.'},
    latitude: 35.18, longitude: 33.36, phone: '+35722000000', email: 'service@example.cy',
    website: 'https://example.cy',
  }]);
  const {container, root} = await render(<PartnerCentresPage/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(api).toHaveBeenCalledWith('/public/partner-locations');
  expect(container.querySelector('iframe[data-testid="partner-google-map"]')).not.toBeNull();
  expect(container.textContent).toContain('Automotive diagnostics and ECU support.');
  expect(container.querySelector('a[href="tel:+35722000000"]')).not.toBeNull();
  expect(container.querySelector('a[href="mailto:service@example.cy"]')).not.toBeNull();
  expect(container.querySelector('a[href="https://example.cy"]')).not.toBeNull();

  await act(async () => root.unmount());
  container.remove();
});

test('partner network still shows Cyprus and useful copy when there are no pins', async () => {
  api.mockResolvedValue([]);
  const {container, root} = await render(<PartnerCentresPage/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  expect(container.querySelector('iframe[data-testid="partner-google-map"]')).not.toBeNull();
  expect(container.textContent).toContain('PARTNER CENTRES');
  expect(container.textContent).toContain('No locations in this filter yet');
  expect(container.textContent).not.toContain('Coming soon');

  await act(async () => root.unmount());
  container.remove();
});

test('partner type filters switch between distributors and workshop centres', async()=>{
 api.mockResolvedValue([
  {id:'dist-1',partner_type:'distributor',name:{en:'RTEQ Distributor'},city:{en:'Larnaca'},latitude:34.9,longitude:33.6},
  {id:'shop-1',partner_type:'workshop_centre',name:{en:'RTEQ Workshop'},city:{en:'Paphos'},latitude:34.8,longitude:32.4},
 ]);
 const{container,root}=await render(<PartnerCentresPage/>);
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,0));});
 expect(container.querySelector('[data-testid="partner-directory-dist-1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="partner-directory-shop-1"]')).not.toBeNull();
 await act(async()=>container.querySelector('[data-testid="partner-filter-distributor"]').click());
 expect(container.querySelector('[data-testid="partner-directory-dist-1"]')).not.toBeNull();
 expect(container.querySelector('[data-testid="partner-directory-shop-1"]')).toBeNull();
 await act(async()=>root.unmount());container.remove();
});
