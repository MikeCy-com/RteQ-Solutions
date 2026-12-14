import { withPortalSettings } from './portal-navigation';

const items = [
  { id: 'overview', path: '/portal' }, { id: 'files', path: '/portal/files' },
  { id: 'invoices', path: '/portal/invoices' }, { id: 'business', path: '/portal/business' },
];

test('Settings follows Invoices rather than the separate Shop footer', () => {
  const nav = withPortalSettings(items);
  expect(nav.map(item => item.id)).toEqual(['overview','files','invoices','portal_settings','business']);
  expect(nav[3].path).toBe('/portal/profile?tab=personal_details');
  expect(items).toHaveLength(4);
});
test('Settings remains reachable without granting an unavailable invoice link', () => {
  expect(withPortalSettings([{id:'overview',path:'/portal'}]).map(item => item.id))
    .toEqual(['overview','portal_settings']);
});
test('Repeated or configured Settings/profile links do not create duplicates', () => {
  const nav = withPortalSettings([...items,{id:'settings',path:'/portal/profile'},
    {id:'profile',path:'/portal/profile?tab=security'}]);
  expect(withPortalSettings(nav)).toEqual(nav);
  expect(nav.filter(item => item.path.startsWith('/portal/profile'))).toHaveLength(1);
});
