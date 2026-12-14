import {administrationPageTabs,administrationNavigationGroups,integrationSettingsTabs,resolveAdministrationTab,resolveIntegrationTab} from './administration-navigation';

const user=(roles=[],permissions=[])=>({roles,permissions});

test('groups Administration into access, platform and commerce categories',()=>{
 const elevated=user(['super_admin'],['users.write','settings.write','ai.manage','operations.alerts.read','dealer.relationships.manage','pos.read','tuning.promotions.manage','marketing.write','sales.social.manage']);
 expect(administrationPageTabs(elevated)).toEqual(['security','users','roles','audit','integrations','operations_alerts','dealer_access','payments','customer_shop']);
 expect(administrationNavigationGroups(elevated)).toEqual([
  {id:'access',items:['security','users','roles','dealer_access']},
  {id:'platform',items:['integrations','operations_alerts','audit']},
  {id:'commerce',items:['payments','customer_shop']},
 ]);
 expect(integrationSettingsTabs(elevated)).toEqual(['overview','ai','email_outbox','delivery_providers','ai_outbox','file_scans','file_retention','social_accounts','pos','role_capabilities','loyalty']);
});

test('retains permission gates for privileged and optional settings categories',()=>{
 const staff=user(['technician'],['settings.write','pos.read']);
 expect(administrationPageTabs(staff)).toEqual(['security','users','audit','integrations','payments']);
 expect(administrationNavigationGroups(staff)).toEqual([
  {id:'access',items:['security','users']},
  {id:'platform',items:['integrations','audit']},
  {id:'commerce',items:['payments']},
 ]);
 expect(integrationSettingsTabs(staff)).toEqual(['overview','email_outbox','ai_outbox','file_scans','file_retention','pos']);
 expect(integrationSettingsTabs(user(['marketing'],['sales.social.manage']))).toEqual(['overview','social_accounts']);
 expect(integrationSettingsTabs(user(['customer'],['tuning.promotions.manage']))).toEqual(['overview','loyalty']);
});

test('customer shop is visible only to marketing editors or administrators with CMS access',()=>{
 expect(administrationPageTabs(user(['sales_rep'],['cms.write']))).not.toContain('customer_shop');
 expect(administrationPageTabs(user(['admin'],['cms.write']))).toContain('customer_shop');
 expect(administrationPageTabs(user(['marketing'],['marketing.write']))).toContain('customer_shop');
});

test.each([
 ['ai','ai'],['ai_settings','ai'],['email_outbox','email_outbox'],['ai_outbox','ai_outbox'],['file_scans','file_scans'],['file_retention','file_retention'],
 ['role_capabilities','role_capabilities'],['loyalty','loyalty'],
])('keeps the legacy direct Administration tab link for %s', (legacyTab,integrationTab)=>{
 expect(resolveAdministrationTab(legacyTab)).toBe('integrations');
 expect(resolveIntegrationTab(legacyTab,null)).toBe(integrationTab);
});

test('payment-provider bookmarks resolve to the Administration payment settings section',()=>{
 expect(resolveAdministrationTab('payment_providers')).toBe('payments');
 expect(resolveAdministrationTab('payments')).toBe('payments');
});

test('Social account management is visible only to roles with the dedicated social-management permission',()=>{
 expect(integrationSettingsTabs(user(['sales_rep'],['sales.social.view','sales.social.create']))).not.toContain('social_accounts');
 expect(integrationSettingsTabs(user(['marketing'],['sales.social.manage']))).toContain('social_accounts');
});

test('AI configuration requires both settings and AI-management permissions',()=>{
 expect(integrationSettingsTabs(user(['admin'],['settings.write']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['ai.manage']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['settings.write','ai.manage']))).toContain('ai');
});
