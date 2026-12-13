"""Role-level security and preference regression coverage for staff alerts."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_notification_roles_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from notification_access import (
    can_receive_staff_event,available_staff_categories,category_for_event,
    permission_for_event,permitted_legacy_notification,staff_category_preferences,
)
from notification_center import roles_for_event,StaffNotificationSettings


def principal(role,**changes):
    return {'id':'staff-1','roles':[role],'status':'active',
            '_session':{'mfa_verified':True},**changes}


def test_each_specialist_only_receives_relevant_role_events():
    assert can_receive_staff_event(principal('technician'),'support.ticket.assigned',
                                   ('technician',),assigned_user_id='staff-1')
    assert not can_receive_staff_event(principal('technician'),'finance.invoice.paid',('finance',))
    assert can_receive_staff_event(principal('finance'),'payment.succeeded',('finance',))
    assert not can_receive_staff_event(principal('finance'),'support.ticket.created',('customer_support',))
    assert can_receive_staff_event(principal('sales_rep'),'sales.opportunity.created',('sales_rep',))
    assert not can_receive_staff_event(principal('sales_rep'),'security.account_changed',('super_admin',))
    assert can_receive_staff_event(principal('marketing'),'cms.published',('marketing',))
    assert can_receive_staff_event(principal('catalogue_manager'),'catalogue.product_created',('catalogue_manager',))
    assert can_receive_staff_event(principal('accountant_read_only'),'invoice.issued',('accountant_read_only',))
    assert not can_receive_staff_event(principal('accountant_read_only'),'support.ticket.created',('technician',))


def test_current_denial_overrides_role_membership_and_stale_recipient_id():
    subject=principal('technician',denials=['support.read'])
    assert not can_receive_staff_event(subject,'support.ticket.assigned',
                                       ('technician',),assigned_user_id='staff-1')
    assert not can_receive_staff_event(principal('technician'),
        'file_order.assigned',('tuning_manager',),assigned_user_id='other-technician')
    assert not can_receive_staff_event(principal('customer'),'support.ticket.assigned',
                                       ('technician',),assigned_user_id='staff-1')


def test_critical_notices_require_verified_mfa_and_cannot_be_muted():
    owner=principal('super_admin',notification_preferences={'in_app':False},
        staff_notification_categories={'communications':False})
    assert can_receive_staff_event(owner,'security.admin_action',('super_admin',))
    assert can_receive_staff_event(owner,'operations.alert',('super_admin',))
    assert not can_receive_staff_event({**owner,'_session':{'mfa_verified':False}},
                                       'security.admin_action',('super_admin',))
    assert not can_receive_staff_event(principal('technician'),'operations.alert',('super_admin',))
    assert can_receive_staff_event({k:v for k,v in owner.items() if k!='_session'},
        'security.admin_action',('super_admin',),require_session_mfa=False)


def test_staff_notification_categories_obey_current_role_and_user_opt_out():
    sales=principal('sales_rep',staff_notification_categories={'sales':False})
    assert 'sales' in available_staff_categories(sales)
    assert 'finance' not in available_staff_categories(sales)
    assert not can_receive_staff_event(sales,'sales.opportunity.created',('sales_rep',))
    assert can_receive_staff_event(principal('sales_rep'),'sales.opportunity.created',('sales_rep',))
    assert 'finance' in available_staff_categories(principal('accountant_read_only'))
    assert not can_receive_staff_event(principal('sales_rep',notification_preferences={'in_app':False}),
                                       'sales.opportunity.created',('sales_rep',))


def test_support_management_and_customer_scoped_legacy_events():
    assert 'tuning' in available_staff_categories(principal('customer_support'))
    assert can_receive_staff_event(principal('customer_support'),
        'file_order.assigned',('customer_support',))
    assert permitted_legacy_notification(principal('customer_support'),
        {'kind':'support_customer_reply'})
    assert not permitted_legacy_notification(principal('sales_rep'),
        {'kind':'customer_note_reminder'})
    admin=principal('admin')
    assert permitted_legacy_notification(admin,{'kind':'operational_alert'})
    assert not permitted_legacy_notification({**admin,'_session':{'mfa_verified':False}},
                                             {'kind':'operational_alert'})


def test_public_preferences_cannot_include_unknown_mandatory_values():
    from pydantic import ValidationError
    assert roles_for_event('unknown.event')==('super_admin',)
    assert category_for_event('security.login')=='critical'
    assert permission_for_event('file_order.assigned')==('file.read','tuning.orders.read')
    assert StaffNotificationSettings(categories={'support':False}).categories=={'support':False}
    with pytest.raises(ValidationError):
        StaffNotificationSettings(categories={'support':'no'})


def test_custom_staff_scope_profile_receives_only_its_effective_permissions():
    sales={
        'id':'custom-1','roles':['regional_sales_coordinator'],'status':'active',
        '_role_scope_profiles':['sales_rep'],
        '_role_capability_overrides':{'regional_sales_coordinator':{'sales.view'}},
        '_session':{'mfa_verified':True},
    }
    assert can_receive_staff_event(sales,'sales.opportunity.assigned',('sales_rep',))
    assert 'sales' in available_staff_categories(sales)
    assert 'finance' not in available_staff_categories(sales)
    assert not can_receive_staff_event(sales,'payment.succeeded',('finance',))
    stripped={**sales,'_role_capability_overrides':{'regional_sales_coordinator':set()}}
    assert not can_receive_staff_event(stripped,'sales.opportunity.assigned',('sales_rep',))


def test_tuning_wallet_manager_can_see_funding_but_not_finance_payments():
    manager=principal('tuning_manager')
    # The tuning manager's default role has no wallet-read capability.
    assert not can_receive_staff_event(manager,'wallet.credit_requested',('tuning_manager',))
    assert not can_receive_staff_event(manager,'payment.review_requested',('finance_manager',))
    assert 'finance' not in available_staff_categories(manager)
    authorized=principal('tuning_manager',grants=['tuning.wallet.read'])
    assert can_receive_staff_event(authorized,'wallet.credit_requested',('tuning_manager',))
    assert not can_receive_staff_event(authorized,'payment.review_requested',('finance_manager',))
    assert 'finance' in available_staff_categories(authorized)
    assert not can_receive_staff_event(principal('tuning_manager',grants=['tuning.wallet.read'],
        denials=['tuning.wallet.read']),'wallet.credit_requested',('tuning_manager',))


def test_business_event_notification_routes_cover_commerce_finance_tuning_and_operations():
    # Keep recipient role routing and category-level permission checks aligned
    # as new event producers are added to the shared outbox.
    cases = {
        'shop.order_paid': ('shop_manager', 'commerce', ('catalog.write', 'pos.read')),
        'payments.provider_failed': ('finance_manager', 'finance', 'finance.read'),
        'invoice.issued': ('finance_manager', 'finance', 'finance.read'),
        'file_order.assigned': ('tuning_manager', 'tuning', ('file.read', 'tuning.orders.read')),
        'support.ticket_assigned': ('customer_support', 'support', 'support.read'),
        'remote_session.requested': ('customer_support', 'remote', ('remote.manage', 'support.read')),
        'cms.published': ('marketing', 'content', 'cms.write'),
        'operations.alert': ('admin', 'critical', 'operations.alerts.read'),
    }
    for kind, (role, category, permission) in cases.items():
        assert role in roles_for_event(kind)
        assert category_for_event(kind) == category
        assert permission_for_event(kind) == permission
