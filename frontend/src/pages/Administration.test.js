import {administrationPageTabs,integrationSettingsTabs,resolveAdministrationTab,resolveIntegrationTab} from './administration-navigation';

const user=(roles=[],permissions=[])=>({roles,permissions});

test('keeps people, audit, security and dealer access in Administration while grouping settings under Integrations',()=>{
 const elevated=user(['super_admin'],['users.write','settings.write','ai.manage','operations.alerts.read','dealer.relationships.manage','pos.read','tuning.promotions.manage']);
 expect(administrationPageTabs(elevated)).toEqual(['security','users','roles','system_health','audit','integrations','operations_alerts','dealer_access']);
 expect(integrationSettingsTabs(elevated)).toEqual(['overview','ai','email_outbox','delivery_providers','ai_outbox','file_scans','file_retention','pos','role_capabilities','loyalty']);
});

test('retains permission gates for privileged and optional integration settings',()=>{
 const staff=user(['technician'],['settings.write','pos.read']);
 expect(administrationPageTabs(staff)).toEqual(['security','users','audit','integrations']);
 expect(integrationSettingsTabs(staff)).toEqual(['overview','email_outbox','ai_outbox','file_scans','file_retention','pos']);
 expect(integrationSettingsTabs(user(['customer'],['tuning.promotions.manage']))).toEqual(['overview','loyalty']);
});

test.each([
 ['ai','ai'],['ai_settings','ai'],
 ['email_outbox','email_outbox'],['ai_outbox','ai_outbox'],['file_scans','file_scans'],['file_retention','file_retention'],
 ['role_capabilities','role_capabilities'],['loyalty','loyalty'],
])('keeps the legacy direct Administration tab link for %s', (legacyTab,integrationTab)=>{
 expect(resolveAdministrationTab(legacyTab)).toBe('integrations');
 expect(resolveIntegrationTab(legacyTab,null)).toBe(integrationTab);
});

test('AI configuration requires both settings and AI-management permissions',()=>{
 expect(integrationSettingsTabs(user(['admin'],['settings.write']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['ai.manage']))).not.toContain('ai');
 expect(integrationSettingsTabs(user(['admin'],['settings.write','ai.manage']))).toContain('ai');
});
