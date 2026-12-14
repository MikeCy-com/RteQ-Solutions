export type CustomerAccount = { account_type?: string; business_approval_state?: string };
export type CustomerDestination = { id: string; href: string; en: string; el: string; glyph: string };

export function limitedAccount(user: CustomerAccount) {
  return user.account_type === 'individual' ||
    (user.account_type === 'business' && user.business_approval_state !== 'approved');
}

export function customerTabs(user: CustomerAccount): CustomerDestination[] {
  const limited = limitedAccount(user);
  return [
    { id: 'home', href: '/home', en: 'Home', el: 'Αρχική', glyph: '⌂' },
    ...(!limited ? [{ id: 'support', href: '/support', en: 'Support', el: 'Υποστήριξη', glyph: '◉' }] : []),
    ...(!limited ? [{ id: 'files', href: '/files', en: 'Files', el: 'Αρχεία', glyph: '▤' }] : []),
    { id: 'assistant', href: '/assistant', en: 'Assistant', el: 'Βοηθός', glyph: '✦' },
    { id: 'more', href: '/more', en: 'More', el: 'Περισσότερα', glyph: '•••' },
  ];
}

export function customerMenu(user: CustomerAccount): CustomerDestination[] {
  const limited = limitedAccount(user);
  return [
    { id: 'shop', href: '/shop', en: 'My Shop', el: 'Το κατάστημά μου', glyph: '▦' },
    ...(!limited ? [
      { id: 'wallet', href: '/wallet', en: 'Wallet', el: 'Πορτοφόλι', glyph: '◈' },
      { id: 'vehicles', href: '/vehicles', en: 'My Garage', el: 'Το γκαράζ μου', glyph: '▱' },
    ] : []),
    { id: 'notifications', href: '/notifications', en: 'Notifications', el: 'Ειδοποιήσεις', glyph: '◉' },
    ...(!limited || user.account_type === 'individual' ? [
      { id: 'invoices', href: '/invoices', en: 'Invoices', el: 'Τιμολόγια', glyph: '▤' },
    ] : []),
    { id: 'settings', href: '/settings', en: 'Settings', el: 'Ρυθμίσεις', glyph: '⚙' },
  ];
}

export function selectedCustomerTab(pathname: string, user: CustomerAccount): string {
  const match = customerTabs(user).find(tab => tab.id !== 'more' &&
    (pathname === tab.href || (tab.id !== 'home' && pathname.startsWith(tab.href + '/'))));
  return match?.id ?? 'more';
}
