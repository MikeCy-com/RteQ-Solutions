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
