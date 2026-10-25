"""Customer 360 contact portal administration fields are permission-scoped."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_customer360_field_policy_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from customer360_policy import technical_view


CONTACT = {
    'id': 'contact-1',
    'name': 'Portal contact',
    'email': 'portal@example.com',
    'portal_user_id': 'user-1',
    'portal_enabled': True,
    'portal_access': 'enabled',
    'portal_permissions': ['customer.read', 'message.read'],
}
PORTAL_FIELDS = {'portal_user_id', 'portal_enabled', 'portal_access', 'portal_permissions'}


def test_contact_access_fields_are_hidden_without_customer_settings_permission():
    for user in (
        {'roles': ['customer_support']},
        {'roles': ['technician']},
        {'roles': ['customer']},
    ):
        view = technical_view(CONTACT, user)
        assert PORTAL_FIELDS.isdisjoint(view)
        assert view['email'] == CONTACT['email']


def test_contact_access_fields_are_visible_to_authorized_settings_staff():
    view = technical_view(CONTACT, {'roles': ['super_admin']})
    assert {key: view[key] for key in PORTAL_FIELDS} == {
        key: CONTACT[key] for key in PORTAL_FIELDS
    }
