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

function canManageCustomerShop(user){
 return user.permissions.includes('marketing.write') ||
  (user.permissions.includes('cms.write') && user.roles.some(role=>['admin','super_admin'].includes(role)));
}

export function administrationPageTabs(user){
 return [
  'security','users',...(user.roles.includes('super_admin')?['roles']:[]),
  'audit','integrations',
  ...(user.permissions.includes('operations.alerts.read')?['operations_alerts']:[]),
  ...(user.permissions.includes('dealer.relationships.manage')?['dealer_access']:[]),
  ...(user.permissions.includes('settings.write')?['payments']:[]),
  ...(canManageCustomerShop(user)?['customer_shop']:[]),
 ];
}

export function administrationNavigationGroups(user){
 const available=new Set(administrationPageTabs(user));
 return [
  {id:'access',items:['security','users','roles','dealer_access']},
  {id:'platform',items:['integrations','operations_alerts','audit']},
  {id:'commerce',items:['payments','customer_shop']},
 ].map(group=>({...group,items:group.items.filter(item=>available.has(item))}))
  .filter(group=>group.items.length);
}

export function integrationSettingsTabs(user){
 const canUsePos=['pos.read','pos.manage','pos.sell'].some(permission=>user.permissions.includes(permission));
 return ['overview',...(user.permissions.includes('settings.write')&&user.permissions.includes('ai.manage')?['ai']:[]),...(user.permissions.includes('settings.write')?['email_outbox',...((user.roles.includes('admin')||user.roles.includes('super_admin'))?['delivery_providers']:[]),'ai_outbox','file_scans','file_retention']:[]),...(user.permissions.includes('sales.social.manage')?['social_accounts']:[]),...(canUsePos?['pos']:[]),...(user.roles.includes('super_admin')?['role_capabilities']:[]),...(user.permissions.includes('tuning.promotions.manage')?['loyalty']:[])];
}

export function resolveAdministrationTab(requestedTab){
 if(LEGACY_INTEGRATION_TABS[requestedTab])return 'integrations';
 if(requestedTab==='payment_providers')return 'payments';
 return requestedTab;
}

export function resolveIntegrationTab(requestedTab,integrationParam){
 return integrationParam||LEGACY_INTEGRATION_TABS[requestedTab]||'overview';
}
