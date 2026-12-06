"""Server-owned staff notification policy. Never trust a browser-supplied role.

The recipient list captured on delivery is not sufficient authorization:
roles, explicit denies, assignments and notification preferences can change.
"""
from core import permissions,staff
from notification_policy import notification_preferences

EVENT_RULES={
 'website_chat':('communications','message.read'),
 'key_quote':('communications','message.read'),
 'support':('support','support.read'),
 'file':('tuning','file.read'),
 'file_order':('tuning',('file.read','tuning.orders.read')),
 'file_service':('tuning','file.read'),
 'tuning':('tuning','file.read'),
 'shop':('commerce',('catalog.write','pos.read')),
 'checkout':('commerce','pos.read'),
 'order':('commerce','pos.read'),
 'catalogue':('commerce','catalog.write'),
 'inventory':('commerce',('catalog.write','pos.read')),
 'sales':('sales','sales.view'),
 'finance':('finance','finance.read'),
 'wallet':('finance',('finance.read','tuning.wallet.read')),
 'report':('critical','report.read'),
 'consent':('customers',('customer.read','marketing.write')),
 'tools':('customers','customer.read'),
 'vehicles':('customers','customer.read'),
 'appointment':('support','support.read'),
 'invoice':('finance','finance.read'),
 'payment':('finance','finance.read'),
 'payments':('finance','finance.read'),
 'refund':('finance','finance.read'),
 'customer':('customers','customer.read'),
 'customer360':('customers','customer.read'),
 'crm':('customers','customer.read'),
 'license':('customers','customer.read'),
 'licenses':('customers','customer.read'),
 'remote':('remote',('remote.manage','support.read')),
 'remote_session':('remote',('remote.manage','support.read')),
 'loyalty':('sales','sales.view'),
 'knowledge':('content','knowledge.write'),
 'cms':('content','cms.write'),
 'marketing':('content','marketing.write'),
 'events':('content','cms.write'),
 'event_registration':('content','cms.write'),
 'registration':('customers','customer.read'),
 'event':('content','cms.write'),
 'ai':('ai','ai.verify'),
 'audit':('critical','audit.read'),
 'pos':('commerce','pos.read'),
 'security':('critical','settings.write'),
 'operations':('critical','operations.alerts.read'),
}
CATEGORIES=(
 'communications','support','tuning','commerce','sales','finance',
 'customers','remote','content','ai',
)
MANDATORY_CATEGORIES=frozenset({'critical'})
CATEGORY_ROLES={
 'communications':{'customer_support','sales_manager','sales_rep','admin','super_admin'},
 'support':{'customer_support','technician','admin','super_admin'},
 'tuning':{'tuning_manager','technician','customer_support','admin','super_admin'},
 'commerce':{'shop_manager','sales_manager','sales_rep','catalogue_manager','catalog_manager','finance_manager','accountant_read_only','admin','super_admin'},
 'sales':{'sales_manager','sales_rep','admin','super_admin'},
 'finance':{'finance','finance_manager','accountant_read_only','tuning_manager','super_admin'},
 'customers':{'customer_support','license_operator','marketing','admin','super_admin'},
 'remote':{'customer_support','technician','admin','super_admin'},
 'content':{'marketing','admin','super_admin'},
 'ai':{'admin','super_admin'},
}


def available_staff_categories(user):
    if not staff(user):return []
    roles=set(user.get('roles') or [])|set(user.get('_role_scope_profiles') or [])
    effective=permissions(user)
    result=[]
    for category in CATEGORIES:
        if not roles&CATEGORY_ROLES[category]:
            continue
        for event_category,required in EVENT_RULES.values():
            if event_category!=category:continue
            required=(required,) if isinstance(required,str) else required
            if set(required)&effective:
                result.append(category)
                break
    return result


def event_prefix(kind):
    return str(kind or '').split('.',1)[0].replace('-','_')


def category_for_event(kind):
    return EVENT_RULES.get(event_prefix(kind),('critical','settings.write'))[0]


def permission_for_event(kind):
    return EVENT_RULES.get(event_prefix(kind),('critical','settings.write'))[1]


def staff_category_preferences(user):
    saved=user.get('staff_notification_categories') or {}
    if not isinstance(saved,dict):saved={}
    return {category:saved.get(category) is not False for category in CATEGORIES}


def can_receive_staff_event(user,kind,recipient_roles=(),assigned_user_id=None,require_session_mfa=True,channel='in_app'):
    if not staff(user) or user.get('status') not in (None,'active'):
        return False
    effective=permissions(user)
    if event_prefix(kind)=='registration' and not (set(user.get('roles') or []) & {'admin','super_admin'} and {'customer.read','customer.write','customer.settings.write'}.issubset(effective)):
        return False
    required=permission_for_event(kind)
    if isinstance(required,str):required=(required,)
    if not any(permission in effective for permission in required):
        return False
    if channel not in ('in_app','email'):return False
    if channel=='email':
        if not (notification_preferences(user)['email'] and
                user.get('email_verified') is True and user.get('email')):
            return False
    if category_for_event(kind)=='critical':
        roles=set(user.get('roles') or [])|set(user.get('_role_scope_profiles') or [])
        if not roles&set(recipient_roles or ()):
            return False
        if event_prefix(kind)=='security' and 'super_admin' not in user.get('roles',[]):
            return False
        if event_prefix(kind)=='operations' and not set(user.get('roles',[]))&{'admin','super_admin'}:
            return False
        if event_prefix(kind) in ('audit','report') and not set(user.get('roles',[]))&{'auditor','finance','finance_manager','admin','super_admin'}:
            return False
        if require_session_mfa and not user.get('_session',{}).get('mfa_verified',False):
            # Security/operations notices must never appear in an unverified
            # staff session even if the recipient ID was persisted previously.
            return False
        return True
    if channel=='in_app' and not notification_preferences(user)['in_app']:
        return False
    if not staff_category_preferences(user)[category_for_event(kind)]:
        return False
    roles=set(user.get('roles') or [])|set(user.get('_role_scope_profiles') or [])
    eligible_roles=set(recipient_roles or ())
    return bool(roles & eligible_roles or 'super_admin' in roles
                or assigned_user_id==user.get('id'))


def permitted_legacy_notification(user,notice):
    kind=notice.get('kind','')
    if kind=='operational_alert':
        return can_receive_staff_event(user,'operations.alert',('admin','super_admin'))
    if kind.startswith('customer_note'):
        return bool(staff(user) and 'customer.notes.read' in permissions(user)
                    and notification_preferences(user)['in_app']
                    and staff_category_preferences(user)['customers'])
    if kind.startswith('support_'):
        return can_receive_staff_event(user,'support.reply',('customer_support','technician'),
                                      assigned_user_id=user.get('id'))
    return False
