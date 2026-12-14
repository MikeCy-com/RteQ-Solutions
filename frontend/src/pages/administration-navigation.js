const LEGACY_INTEGRATION_TABS={
 ai:'ai',
 ai_settings:'ai',
 email_outbox:'email_outbox',
 delivery_providers:'delivery_providers',
 ai_outbox:'ai_outbox',
 file_scans:'file_scans',
 file_retention:'file_retention',
 role_capabilities:'role_capabilities',
};

const hasAny=(permissions,values)=>values.some(value=>permissions.includes(value));

export function administrationNavigationGroups(user){
 const roles=user?.roles||[];
 const permissions=user?.permissions||[];
 const canUsePos=hasAny(permissions,['pos.read','pos.manage','pos.sell']);
 const canManageShop=permissions.includes('marketing.write')||
  (roles.some(role=>['admin','super_admin'].includes(role))&&permissions.includes('cms.write'));
 const canManagePayments=permissions.includes('settings.write')&&
  permissions.includes('payments.events.view')&&roles.some(role=>['admin','super_admin'].includes(role));
 const access=[
  {id:'security',description:'Sessions, MFA and incident response.'},
  {id:'users',description:'People, staff roles and account access.'},
  ...(roles.includes('super_admin')?[{id:'roles',description:'Role capabilities and privileged access.'}]:[]),
  ...(permissions.includes('dealer.relationships.manage')?[{id:'dealer_access',description:'Dealer organisations and delegated access.'}]:[]),
  {id:'audit',description:'Trace changes and review the audit history.'},
 ];
 const business=[
  ...(canManagePayments?[{id:'payment_providers',description:'Stripe, Revolut and payment readiness.'}]:[]),
  ...(canManageShop?[{id:'customer_shop',description:'Manage what customers see in My Shop.'}]:[]),
  ...(canUsePos?[{id:'pos',description:'Registers, terminals, receipts and cashier shifts.'}]:[]),
  ...(permissions.includes('tuning.promotions.manage')?[{id:'loyalty',description:'Points, rewards and loyalty rules.'}]:[]),
 ];
 const groups=[
  {id:'access',label:'Access & security',items:access},
  {id:'business',label:'Business setup',items:business},
  {id:'connections',label:'Connections & services',items:[{id:'integrations',description:'Email, AI, storage, scanning and service integrations.'}]},
  {id:'operations',label:'Operations',items:permissions.includes('operations.alerts.read')?[{id:'operations_alerts',description:'System health, incidents and operational alerts.'}]:[]},
 ];
 return groups.filter(group=>group.items.length);
}

export function administrationPageTabs(user){
 return administrationNavigationGroups(user).flatMap(group=>group.items.map(item=>item.id));
}

export function integrationSettingsTabs(user){
 const roles=user?.roles||[];
 const permissions=user?.permissions||[];
 return ['overview',
  ...(permissions.includes('settings.write')&&permissions.includes('ai.manage')?['ai']:[]),
  ...(permissions.includes('settings.write')?[
   'email_outbox',
   ...(roles.some(role=>['admin','super_admin'].includes(role))?['delivery_providers']:[]),
   'ai_outbox','file_scans','file_retention',
  ]:[]),
  ...(roles.includes('super_admin')?['role_capabilities']:[]),
 ];
}

export function resolveAdministrationTab(requestedTab,integrationParam){
 if(requestedTab==='integrations'&&['pos','loyalty'].includes(integrationParam))return integrationParam;
 return LEGACY_INTEGRATION_TABS[requestedTab]?'integrations':requestedTab;
}

export function resolveIntegrationTab(requestedTab,integrationParam){
 if(integrationParam&&!['pos','loyalty'].includes(integrationParam))return integrationParam;
 return LEGACY_INTEGRATION_TABS[requestedTab]||'overview';
}
