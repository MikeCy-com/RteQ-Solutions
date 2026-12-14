import {administrationNavigationGroups,administrationPageTabs,integrationSettingsTabs,resolveAdministrationTab,resolveIntegrationTab} from './administration-navigation';

const user=(roles=[],permissions=[])=>({roles,permissions});

test('groups Administration into access, business setup, connections and operations',()=>{
 const elevated=user(['super_admin'],['users.write','settings.write','payments.events.view','cms.write','ai.manage','operations.alerts.read','dealer.relationships.manage','pos.read','tuning.promotions.manage']);
 expect(administrationPageTabs(elevated)).toEqual([
  'security','users','roles','dealer_access','audit',
  'payment_providers','customer_shop','pos','loyalty',
  'integrations','operations_alerts',
 ]);
 expect(administrationNavigationGroups(elevated).map(group=>group.id)).toEqual(['access','business','connections','operations']);
 expect(integrationSettingsTabs(elevated)).toEqual(['overview','ai','email_outbox','delivery_providers','ai_outbox','file_scans','file_retention','role_capabilities']);
});

test('keeps sensitive business settings behind the correct permissions',()=>{
 const staff=user(['technician'],['settings.write','pos.read']);
 expect(administrationPageTabs(staff)).toEqual(['security','users','audit','pos','integrations']);
 expect(integrationSettingsTabs(staff)).toEqual(['overview','email_outbox','ai_outbox','file_scans','file_retention']);
 const limited=user(['marketing'],['marketing.write']);
 expect(administrationPageTabs(limited)).toContain('customer_shop');
 expect(administrationPageTabs(limited)).not.toContain('payment_providers');
 expect(administrationPageTabs(limited)).not.toContain('dealer_access');
 expect(administrationPageTabs(user(['finance'],['payments.events.view']))).not.toContain('payment_providers');
 expect(administrationPageTabs(user(['admin'],['settings.write']))).toContain('payment_providers');
});

test.each([
 ['ai','integrations','ai'],
 ['ai_settings','integrations','ai'],
 ['email_outbox','integrations','email_outbox'],
 ['delivery_providers','integrations','delivery_providers'],
 ['ai_outbox','integrations','ai_outbox'],
 ['file_scans','integrations','file_scans'],
 ['file_retention','integrations','file_retention'],
 ['role_capabilities','integrations','role_capabilities'],
])('keeps legacy integration link %s', (legacyTab,expectedTab,integrationTab)=>{
 expect(resolveAdministrationTab(legacyTab)).toBe(expectedTab);
 expect(resolveIntegrationTab(legacyTab,null)).toBe(integrationTab);
});

test('moves the former POS and loyalty integration links into their own Administration sections',()=>{
 expect(resolveAdministrationTab('integrations','pos')).toBe('pos');
 expect(resolveAdministrationTab('integrations','loyalty')).toBe('loyalty');
 expect(resolveAdministrationTab('loyalty')).toBe('loyalty');
});

test('AI configuration requires both settings and AI-management permissions',()=>{
 expect(integrationSettingsTabs(user(['admin'],['settings.write']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['ai.manage']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['settings.write','ai.manage']))).toContain('ai');
});
