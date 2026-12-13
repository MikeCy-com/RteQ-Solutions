const LEGACY_INTEGRATION_TABS={
 ai:'ai',
 ai_settings:'ai',
 email_outbox:'email_outbox',
 delivery_providers:'delivery_providers',
 ai_outbox:'ai_outbox',
 file_scans:'file_scans',
 file_retention:'file_retention',
 role_capabilities:'role_capabilities',
 loyalty:'loyalty',
};

export function administrationPageTabs(user){
 return ['security','users',...(user.roles.includes('super_admin')?['roles','system_health']:[]),'audit','integrations',...(user.permissions.includes('operations.alerts.read')?['operations_alerts']:[]),...(user.permissions.includes('dealer.relationships.manage')?['dealer_access']:[])];
}

export function integrationSettingsTabs(user){
 const canUsePos=['pos.read','pos.manage','pos.sell'].some(permission=>user.permissions.includes(permission));
 return ['overview',...(user.permissions.includes('settings.write')&&user.permissions.includes('ai.manage')?['ai']:[]),...(user.permissions.includes('settings.write')?['email_outbox',...((user.roles.includes('admin')||user.roles.includes('super_admin'))?['delivery_providers']:[]),'ai_outbox','file_scans','file_retention']:[]),...(canUsePos?['pos']:[]),...(user.roles.includes('super_admin')?['role_capabilities']:[]),...(user.permissions.includes('tuning.promotions.manage')?['loyalty']:[])];
}

export function resolveAdministrationTab(requestedTab){
 return LEGACY_INTEGRATION_TABS[requestedTab]?'integrations':requestedTab;
}

export function resolveIntegrationTab(requestedTab,integrationParam){
 return integrationParam||LEGACY_INTEGRATION_TABS[requestedTab]||'overview';
}
