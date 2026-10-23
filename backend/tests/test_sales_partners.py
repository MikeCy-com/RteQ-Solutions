"""Pure validation tests for the sales partner lifecycle."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_partner_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError
from sales_partners import PartnerProfileInput, partner_transition, partner_view


class PartnerLifecycleTests(unittest.TestCase):
    def test_application_requires_submission_and_independent_approval_transition(self):
        self.assertEqual(partner_transition('application', 'submit'), 'pending_approval')
        self.assertEqual(partner_transition('pending_approval', 'approve'), 'active')
        self.assertEqual(partner_transition('pending_approval', 'reject'), 'rejected')

    def test_suspension_requires_resubmission_before_reactivation(self):
        self.assertEqual(partner_transition('active', 'suspend'), 'suspended')
        self.assertEqual(partner_transition('suspended', 'reinstate'), 'pending_approval')
        with self.assertRaises(ValueError):
            partner_transition('suspended', 'approve')

    def test_terminated_profile_is_terminal(self):
        self.assertEqual(partner_transition('active', 'terminate'), 'terminated')
        with self.assertRaises(ValueError):
            partner_transition('terminated', 'reinstate')

    def test_profile_rejects_duplicate_products_and_naive_contract_times(self):
        with self.assertRaises(ValidationError):
            PartnerProfileInput(partner_type='reseller', approved_product_ids=['p-1', 'p-1'])
        with self.assertRaises(ValidationError):
            PartnerProfileInput(partner_type='reseller', contract_starts_at='2026-01-01T10:00:00')

    def test_partner_view_contains_only_profile_fields_and_existing_org_label(self):
        result = partner_view({
            'id': 'partner-1', 'organization_id': 'org-1', 'partner_type': 'reseller', 'status': 'active',
            'revision': 3, 'created_by': 'staff-1', 'decision_history': [{'reason': 'private review'}],
            'payment_terms': 'Net 30', 'approved_product_ids': ['product-1'],
        }, 'Example Partner')
        self.assertEqual(result['organization_name'], 'Example Partner')
        self.assertEqual(result['payment_terms'], 'Net 30')
        self.assertNotIn('created_by', result)
        self.assertNotIn('decision_history', result)


if __name__ == '__main__':
    unittest.main()

