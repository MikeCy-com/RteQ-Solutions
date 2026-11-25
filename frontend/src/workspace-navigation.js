const ACCOUNTING_CHILDREN = [
  { id: 'payments', label_key: 'payment_providers', path: '/workspace/payments', icon: 'receipt', permission: 'payments.events.view' },
  { id: 'reports', label_key: 'reports', path: '/workspace/reports', icon: 'chart', permission: 'report.read' },
  { id: 'sales', label_key: 'sales_management', path: '/workspace/sales', icon: 'chart', permission: 'sales.opportunities.view' },
  { id: 'sales_partners', label_key: 'sales_partners', path: '/workspace/sales/partners', icon: 'users', permission: 'sales.partners.view' },
  { id: 'sales_quotes', label_key: 'sales_quotes', path: '/workspace/sales/quotes', icon: 'receipt', permission: 'sales.quotes.view' },
  { id: 'sales_orders', label_key: 'sales_orders', path: '/workspace/sales/orders', icon: 'receipt', permission: 'sales.quotes.view' },
];
const MARKETING_CHILDREN = [
  { id: 'social_commerce', label_key: 'social_commerce', path: '/workspace/marketing/social', icon: 'share', permission: 'sales.social.view' },
];

function allowed(item, permissions) {
  if (!item || item.visible === false) return false;
  if (Array.isArray(item.permissions)) return item.permissions.some(value => permissions.includes(value));
  return !item.permission || permissions.includes(item.permission);
}

export function buildWorkspaceNavigation(configured, permissions, portal = false) {
  const source = Array.isArray(configured) ? configured : [];
  const grants = Array.isArray(permissions) ? permissions : [];
  if (portal) return { items: source.filter(item => allowed(item, grants)), accountingChildren: [], marketingChildren: [] };

  const byId = new Map(source.map(item => [item.id, item]));
  const accountingChildren = ACCOUNTING_CHILDREN
    .map(fallback => {
      const saved = byId.get(fallback.id);
      if (saved?.visible === false) return null;
      return { ...fallback, ...(saved || {}), path: fallback.path };
    })
    .filter(item => allowed(item, grants));
  const marketingChildren = MARKETING_CHILDREN
    .map(fallback => {
      const saved = byId.get(fallback.id);
      if (saved?.visible === false) return null;
      return { ...fallback, ...(saved || {}), path: fallback.path };
    })
    .filter(item => allowed(item, grants));

  const accountingSaved = byId.get('accounting');
  const accountingRootAllowed = allowed(accountingSaved, grants);
  const accountingRoot = accountingSaved || {
    id: 'accounting', label_key: 'accounting', path: '/workspace/accounting', icon: 'receipt',
  };
  const rootItems = source.filter(item =>
    !['payments', 'reports', 'sales', 'crm_leads', 'sales_partners', 'sales_quotes', 'sales_orders', 'social_commerce', 'dealer_access', 'pos'].includes(item.id) &&
    item.id !== 'accounting' && allowed(item, grants)
  );
  if (accountingRootAllowed || accountingChildren.length) {
    const savedIndex = source.findIndex(item => item.id === 'accounting');
    const index = savedIndex < 0 ? rootItems.length : Math.min(savedIndex, rootItems.length);
    rootItems.splice(index, 0, { ...accountingRoot, canNavigate: accountingRootAllowed });
  }
  // CRM is an independent customer/sales workspace, not an Accounting sub-menu.
  const crmFallback = { id: 'crm_leads', label_key: 'crm_leads', label: {en:'CRM · Leads & Contacts',el:'CRM · Επαφές & Υποψήφιοι'}, path: '/workspace/crm/leads', icon: 'users', permission: 'sales.opportunities.view' };
  const crmSaved=byId.get('crm_leads');
  const crmItem={...crmFallback,...(crmSaved||{}),path:crmFallback.path};
  if(allowed(crmItem,grants)){
    const accountingIndex=rootItems.findIndex(item=>item.id==='accounting');
    rootItems.splice(accountingIndex<0?0:accountingIndex+1,0,crmItem);
  }
  // A salesperson may use Social Commerce without access to campaign administration.
  // Keep the permitted child reachable under a non-clickable Marketing heading.
  const marketingSaved = byId.get('marketing');
  if (marketingChildren.length && !rootItems.some(item => item.id === 'marketing')) {
    rootItems.push({ ...(marketingSaved || { id: 'marketing', label_key: 'marketing', path: '/workspace/marketing', icon: 'megaphone' }), canNavigate: false });
  }
  return { items: rootItems, accountingChildren, marketingChildren };
}
