// Presentation only: use already permission-filtered items, never invent account access.
export function withPortalSettings(items) {
  const result = items.filter(item => item.id !== 'portal_settings' && item.id !== 'settings' &&
    item.path?.split('?')[0] !== '/portal/profile');
  const invoice = result.findIndex(item => item.path?.split('?')[0] === '/portal/invoices');
  result.splice(invoice < 0 ? result.length : invoice + 1, 0, {
    id: 'portal_settings', label_key: 'settings', icon: 'settings',
    path: '/portal/profile?tab=personal_details', visible: true,
  });
  return result;
}

export function portalMobileTabs(items, { shop = false, assistant = false, home = '/portal' } = {}) {
  const tabs = [{ id: 'home', path: home, icon: 'home' }];
  if (shop) tabs.push({ id: 'shop', path: '/portal/shop', icon: 'store' });
  const files = items.find(item => item.path === '/portal/files');
  if (files) tabs.push({ id: 'files', path: files.path, icon: 'file' });
  if (assistant) tabs.push({ id: 'assistant', path: '/portal/assistant', icon: 'message' });
  return tabs;
}

export function portalTabActive(tab, pathname) {
  return pathname === tab.path || (tab.id !== 'home' && pathname.startsWith(tab.path + '/'));
}
