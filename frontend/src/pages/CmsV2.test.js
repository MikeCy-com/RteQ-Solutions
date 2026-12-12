import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import CmsV2 from './CmsV2';

let mockRoles = [];
jest.mock('../context', () => ({useApp: () => ({
  t: key => key,
  local: value => typeof value === 'string' ? value : value?.en || value?.el || '',
  error: jest.fn(),
  user: {roles: mockRoles, permissions: ['cms.write', 'cms.publish']},
  refreshConfig: jest.fn(),
  language: 'en',
})}));

jest.mock('react-router-dom', () => {
  const ReactLib = jest.requireActual('react');
  return {Link: ({to, children, ...props}) => ReactLib.createElement('a', {href: to, ...props}, children)};
});

jest.mock('../api', () => ({api: jest.fn(), uploadFile: jest.fn()}));
jest.mock('../hooks', () => ({useResourceEffect: (effect, deps) => require('react').useEffect(effect, deps)}));
jest.mock('../components/CmsFields', () => ({
  StructuredFields: () => null,
  LocaleField: ({label, value, onChange, id}) => <label>{label}<input data-testid={id} value={value?.en || ''} onChange={event => onChange({...value, en: event.target.value})}/></label>,
}));
jest.mock('../components/CmsContentBlocks', () => ({ContentBlocksEditor: () => <div data-testid="content-block-editor"/>, ContentBlocksPreview: () => null}));
jest.mock('../components/shop/PresentationPanel', () => () => null);
jest.mock('../components/PartnerLocationsAdmin', () => () => <div data-testid="partner-location-admin"/>);
jest.mock('../components/Elements', () => {
  const ReactLib = jest.requireActual('react');
  return {
    PageHeading: ({title}) => ReactLib.createElement('h1', null, title),
    Button: ({children, ...props}) => ReactLib.createElement('button', props, children),
    Field: ({label, children}) => ReactLib.createElement('label', null, label, children),
    Modal: ({open, children}) => open ? ReactLib.createElement('div', null, children) : null,
    FormActions: () => null,
    Badge: ({value}) => ReactLib.createElement('span', null, value),
    Empty: () => ReactLib.createElement('div', null, 'Empty'),
    SearchInput: props => ReactLib.createElement('input', props),
    Notice: ({children}) => ReactLib.createElement('div', null, children),
    DateText: () => null,
  };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function siteDraft() {
  return {
    id: 'site', revision: 1, workflow: 'draft',
    data: {
      brand: {name: 'RTEQ', logo: '/brand/logo.svg', accent: '#F97316', hero_image: ''},
      content: {}, labels: {en: {}, el: {}}, public_nav: [], admin_nav: [], portal_nav: [], categories: [],
      composition: {
        sections: [], footer: {socials: []}, contact: {}, static_pages: {},
        module_pages: {
          events: {title: {en: '', el: ''}, description: {en: '', el: ''}, sections: []},
          training: {title: {en: '', el: ''}, description: {en: '', el: ''}, sections: []},
          partner_centres: {title: {en: '', el: ''}, description: {en: '', el: ''}, sections: []},
        },
      },
    },
  };
}

async function render(element) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => { root.render(element); await Promise.resolve(); });
  return {container, root};
}

beforeEach(() => {
  mockRoles = [];
  api.mockImplementation((path, method) => {
    if (path === '/cms/site' && !method) return Promise.resolve(siteDraft());
    if (path.startsWith('/cms/entries/')) return Promise.resolve([]);
    if (path === '/cms/site' && method === 'PUT') return Promise.resolve(siteDraft());
    return Promise.resolve([]);
  });
});

afterEach(() => api.mockReset());

test('hourly appointment windows are saved as separate bookable sessions',async()=>{
 let id=0;Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:()=>`test-${++id}`}});
 const original=api.getMockImplementation();
 api.mockImplementation((path,method,data)=>method==='POST'&&path==='/cms/entries/events'?Promise.resolve({...data,id:'saved-event'}):original(path,method,data));
 const {container,root}=await render(<CmsV2/>);
 await act(async()=>container.querySelector('[data-testid="cms-tab-events"]').click());
 await act(async()=>container.querySelector('[data-testid="cms-add-events"]').click());
 for(const [field,value] of [['entry-event-start','2027-06-10T18:00'],['entry-event-end','2027-06-10T22:00'],['entry-event-venue','Venue A']]){
  await act(async()=>{const input=container.querySelector(`[data-testid="${field}"]`);Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));});
 }
 await act(async()=>container.querySelector('[data-testid="entry-add-location"]').click());
 const greekVenue=container.querySelector('[data-testid="entry-location-el-0"]');
 await act(async()=>{Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set.call(greekVenue,'Χώρος Α');greekVenue.dispatchEvent(new Event('input',{bubbles:true}));});
 expect(container.querySelector('[data-testid="entry-location-start-0"]').value).toBe('18:00');
 expect(container.querySelector('[data-testid="entry-location-end-0"]').value).toBe('22:00');
 await act(async()=>container.querySelector('[data-testid="entry-save-draft"]').click());
 const saved=api.mock.calls.find(([path,method])=>path==='/cms/entries/events'&&method==='POST')[2];
 expect(saved.event_sessions).toHaveLength(4);
 expect(saved.event_sessions.map(s=>s.starts_at)).toEqual(['2027-06-10T15:00:00.000Z','2027-06-10T16:00:00.000Z','2027-06-10T17:00:00.000Z','2027-06-10T18:00:00.000Z']);
 expect(saved.event_sessions.every(s=>s.location.en==='Venue A')).toBe(true);
 expect(new Set(saved.event_sessions.map(s=>s.id)).size).toBe(4);
 await act(async()=>root.unmount());container.remove();
});

test('standalone landing editors stay in their module tabs and save through the site workflow', async () => {
  const {container, root} = await render(<CmsV2/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });

  await act(async () => { container.querySelector('[data-testid="cms-tab-events"]').click(); });
  expect(container.querySelector('[data-testid="cms-module-landing-events"]')).not.toBeNull();
  expect(container.querySelector('[data-testid="cms-static-page-events"]')).toBeNull();
  expect(container.querySelector('[data-testid="cms-save-draft"]')).not.toBeNull();

  await act(async () => {
    const input = container.querySelector('[data-testid="module-page-title-events"]');
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(input, 'Community events');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.dispatchEvent(new Event('change', {bubbles: true}));
  });
  await act(async () => { container.querySelector('[data-testid="cms-save-draft"]').click(); await Promise.resolve(); });
  expect(api).toHaveBeenCalledWith('/cms/site', 'PUT', expect.objectContaining({
    data: expect.objectContaining({composition: expect.objectContaining({module_pages: expect.objectContaining({
      events: expect.objectContaining({title: expect.objectContaining({en: 'Community events'})}),
    })})}),
  }));

  await act(async () => { container.querySelector('[data-testid="cms-tab-training"]').click(); await new Promise(resolve => setTimeout(resolve, 0)); });
  expect(container.querySelector('[data-testid="cms-module-landing-training"]')).not.toBeNull();

  await act(async () => { container.querySelector('[data-testid="cms-tab-partner_centres"]').click(); });
  expect(container.querySelector('[data-testid="cms-module-landing-partner_centres"]')).not.toBeNull();
  expect(container.querySelector('[data-testid="partner-location-admin"]')).not.toBeNull();

  await act(async () => root.unmount());
  container.remove();
});

test('Website Pages lists ordinary static pages without duplicating standalone modules', async () => {
  const {container, root} = await render(<CmsV2/>);
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
  await act(async () => { container.querySelector('[data-testid="cms-tab-pages"]').click(); });

  for (const pageId of [
    'services', 'service-cars', 'service-marine', 'service-motorcycles', 'service-trucks', 'service-agricultural',
    'service-ecu-file-service', 'service-remote-technician-support',
    'service-tools-software', 'support', 'company', 'contact', 'privacy-policy',
    'terms-and-conditions', 'refund-returns', 'rights-reserved',
  ]) {
    expect(container.querySelector(`[data-testid="cms-static-page-${pageId}"]`)).not.toBeNull();
  }
  await act(async () => { container.querySelector('[data-testid="cms-static-page-service-cars"]').click(); });
  expect(container.querySelector('[data-testid="static-page-image-service-cars"]')).not.toBeNull();
  expect(container.querySelector('[data-testid="cms-static-page-live-preview"] iframe')?.getAttribute('src')).toBe('/services?category=cars');
  for (const standalonePageId of ['events', 'training', 'partner_centres']) {
    expect(container.querySelector(`[data-testid="cms-static-page-${standalonePageId}"]`)).toBeNull();
  }

  await act(async () => root.unmount());
  container.remove();
});

test('Super Admin confirms the saved website revision without typing a reason', async () => {
  mockRoles = ['super_admin'];
  let site = siteDraft();
  api.mockImplementation(async (path, method, body) => {
    if (path === '/cms/site' && method === 'PUT') site = {...site, data: body.data, revision: 2};
    if (path === '/cms/site/review') site = {...site, workflow: body.action === 'submit' ? 'in_review' : 'published'};
    return path.startsWith('/cms/site') ? site : [];
  });
  const {container, root} = await render(<CmsV2/>);
  const get = id => container.querySelector('[data-testid="' + id + '"]');
  const click = id => act(async () => { get(id).click(); });
  await click('cms-tab-events');
  await act(async () => {
    const input = get('module-page-title-events');
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(input, 'New title');
    input.dispatchEvent(new Event('input', {bubbles: true}));
  });
  expect(get('cms-submit-site-review').disabled).toBe(true);
  await click('cms-save-draft');
  await click('edit-cancel');
  expect(api.mock.calls.filter(call => call[1] === 'PUT')).toHaveLength(0);
  expect(get('module-page-title-events').value).toBe('New title');
  await click('cms-save-draft');
  await click('edit-confirm');
  expect(api.mock.calls.filter(call => call[1] === 'PUT')).toHaveLength(1);
  await click('cms-submit-site-review');
  expect(get('site-review-reason')).toBeNull();
  await click('edit-confirm');
  await click('cms-publish-site');
  await click('edit-cancel');
  expect(api.mock.calls.filter(call => call[0] === '/cms/site/review')).toHaveLength(1);
  await click('cms-publish-site');
  await click('edit-confirm');
  expect(api).toHaveBeenCalledWith('/cms/site/review', 'POST', {
    action: 'publish', revision: 2, reason: 'Super Admin confirmed publish · website · v2',
  });
  await act(async () => root.unmount());
  container.remove();
});

test('other website editors still give a review reason', async () => {
  const {container, root} = await render(<CmsV2/>);
  await act(async () => { container.querySelector('[data-testid="cms-submit-site-review"]').click(); });
  expect(container.querySelector('[data-testid="site-review-reason"]').required).toBe(true);
  await act(async () => root.unmount());
  container.remove();
});
