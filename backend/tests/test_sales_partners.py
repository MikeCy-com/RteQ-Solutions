"""Pure validation tests for the sales partner lifecycle."""
import os
import io
import json
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_partner_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError
from sales_partners import (
    PartnerProfileInput, PartnerQuoteCreate, PartnerQuoteRequestCreate, build_partner_asset_pack, partner_campaign_links,
    partner_catalog_price_view, partner_catalog_product_view, partner_order_view, partner_sales_order_view,
    partner_contract_is_current, partner_quote_request_transition, partner_quote_request_view, partner_transition, partner_view,
)


class PartnerLifecycleTests(unittest.TestCase):
    def test_partner_campaign_pack_has_localized_copy_tracked_links_and_safe_image(self):
        product = {
            'slug': 'diagnostic-tool', 'sku': 'TOOL-1',
            'title': {'en': 'Diagnostic tool', 'el': 'Διαγνωστικό εργαλείο'},
            'description': {'en': 'Workshop diagnostics', 'el': 'Διαγνωστικά συνεργείου'},
            'brand': 'RTEQ', 'category': 'Tools',
        }
        code = '0123456789abcdef0123456789abcdef'
        links = partner_campaign_links(product, code, 'https://shop.example/')
        self.assertIn('/products/diagnostic-tool?', links['en'])
        self.assertIn('/el/products/diagnostic-tool?', links['el'])
        self.assertIn('utm_source=partner', links['en'])
        self.assertIn('utm_medium=referral', links['en'])
        self.assertIn(f'rteq_ref={code}', links['el'])
        image = b'RIFF0000WEBPsample'
        archive = zipfile.ZipFile(io.BytesIO(build_partner_asset_pack(product, links, image, '/api/v1/media/public-id')))
        self.assertIn('copy/en/caption.txt', archive.namelist())
        self.assertIn('copy/el/caption.txt', archive.namelist())
        self.assertIn('assets/product-image.webp', archive.namelist())
        self.assertIn('https://shop.example/products/diagnostic-tool?', archive.read('copy/en/caption.txt').decode())
        self.assertIn('Διαγνωστικά συνεργείου', archive.read('copy/el/caption.txt').decode())
        self.assertEqual(archive.read('assets/product-image.webp'), image)
        manifest = json.loads(archive.read('product.json'))
        self.assertEqual(manifest['embedded_image'], 'assets/product-image.webp')
        self.assertNotIn('pricing', manifest)
        self.assertNotIn('storage_path', manifest)

    def test_non_affiliate_partner_campaign_links_do_not_contain_referral_code(self):
        links = partner_campaign_links({'slug': 'product-1'}, origin='https://shop.example')
        self.assertNotIn('rteq_ref', links['en'])

    def test_partner_quote_request_requires_distinct_product_variant_rows_and_safe_transitions(self):
        with self.assertRaises(ValidationError):
            PartnerQuoteRequestCreate(items=[
                {'product_id': 'p-1', 'variant_id': 'v-1', 'quantity': 2},
                {'product_id': 'p-1', 'variant_id': 'v-1', 'quantity': 4},
            ])
        self.assertEqual(partner_quote_request_transition('submitted', 'reviewing'), 'reviewing')
        self.assertEqual(partner_quote_request_transition('reviewing', 'responded'), 'responded')
        with self.assertRaises(ValueError):
            partner_quote_request_transition('closed', 'reviewing')
        self.assertEqual(PartnerQuoteCreate(revision=3).revision, 3)
        with self.assertRaises(ValidationError):
            PartnerQuoteCreate(revision=0)

    def test_partner_quote_request_projection_marks_estimate_as_non_binding_and_hides_tenant_ids(self):
        result = partner_quote_request_view({
            'id': 'request-1', 'request_no': 'PQR-2026-ABCDEF12', 'organization_id': 'org-private',
            'status': 'submitted', 'currency': 'EUR', 'subtotal_estimate_minor': 5000,
            'items': [{'title': 'Tool', 'sku': 'SKU-1', 'quantity': 2, 'unit_price_minor': 2500,
                'line_total_minor': 5000, 'product_id': 'product-private'}],
        })
        self.assertEqual(result['estimate_status'], 'indicative_pre_tax_not_a_quote')
        self.assertNotIn('organization_id', result)
        self.assertNotIn('product_id', result['items'][0])

    def test_partner_quote_projection_exposes_only_safe_quote_status_and_totals(self):
        result = partner_quote_request_view(
            {'id': 'request-1', 'request_no': 'PQR-2026-ABCDEF12', 'organization_id': 'org-private',
             'status': 'responded', 'currency': 'EUR', 'subtotal_estimate_minor': 5000, 'items': []},
            formal_quote={
                'id': 'quote-internal', 'quote_no': 'PQ-2026-ABCD1234', 'title': 'Workshop quote',
                'status': 'approved', 'customer_response_status': 'accepted', 'currency': 'EUR',
                'net_subtotal_minor': 4500, 'internal_notes': 'private', 'contact_email': 'private@example.test',
                'sales_order_status': 'pending_tax_review', 'sales_order_tax_status': 'pending_review',
            },
        )
        self.assertEqual(result['formal_quote']['reference'], 'PQ-2026-ABCD1234')
        self.assertEqual(result['formal_quote']['response_status'], 'accepted')
        self.assertNotIn('internal_notes', result['formal_quote'])
        self.assertNotIn('contact_email', result['formal_quote'])
        self.assertNotIn('organization_id', result)

    def test_partner_sales_order_projection_shows_pending_tax_without_private_fields(self):
        result = partner_sales_order_view({
            'id': 'order-1', 'partner_organization_id': 'org-private', 'customer_id': 'private-customer',
            'status': 'pending_tax_review', 'payment_status': 'not_requested',
            'tax_status': 'pending_review', 'fulfillment_status': 'blocked_pending_tax_review',
            'net_subtotal_minor': 4500, 'currency': 'EUR',
            'lines': [{'title': 'Tool', 'sku': 'TOOL-1', 'quantity': 1, 'unit_price_minor': 4500,
                       'price_rule_id': 'internal-rule', 'product_id': 'private-product'}],
        })
        self.assertEqual(result['source'], 'sales_quote')
        self.assertEqual(result['subtotal_minor'], 4500)
        self.assertEqual(result['tax_status'], 'pending_review')
        self.assertNotIn('partner_organization_id', result)
        self.assertNotIn('customer_id', result)
        self.assertNotIn('price_rule_id', result['items'][0])
        self.assertNotIn('product_id', result['items'][0])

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

    def test_partner_catalog_requires_an_active_contract_window(self):
        current = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
        self.assertTrue(partner_contract_is_current({
            'status': 'active', 'contract_starts_at': '2026-10-01T00:00:00Z',
            'contract_ends_at': '2026-11-01T00:00:00Z',
        }, current))
        self.assertFalse(partner_contract_is_current({'status': 'suspended'}, current))
        self.assertFalse(partner_contract_is_current({
            'status': 'active', 'contract_ends_at': '2026-10-23T12:00:00Z',
        }, current))
        self.assertFalse(partner_contract_is_current({
            'status': 'active', 'contract_starts_at': '2026-10-23T12:00:00',
        }, current))

    def test_partner_catalog_projection_omits_internal_cost_and_disables_checkout(self):
        product = {
            'id': 'product-1', 'cost_price_minor': 2500, 'internal_supplier_notes': 'private',
            'publication': {
                'slug': 'diagnostic-tool', 'title': {'en': 'Diagnostic tool', 'el': 'Εργαλείο'},
                'description': {'en': 'Approved product'}, 'image': '/media/tool.png',
                'price_minor': 9900, 'currency': 'EUR', 'product_type': 'physical', 'sku': 'SKU-1',
                'variants': [{'id': 'variant-1', 'sku': 'SKU-1-A', 'name': 'Variant A',
                    'price_minor': 10900, 'cost_price_minor': 3000, 'status': 'active'}],
            },
        }
        result = partner_catalog_product_view(product, {'unit_price_minor': 9500, 'currency': 'EUR'})
        self.assertEqual(result['pricing'], {
            'unit_price_minor': 9500, 'currency': 'EUR', 'tax_status': 'not_calculated', 'checkout_enabled': False,
        })
        self.assertEqual(result['variants'][0]['id'], 'variant-1')
        self.assertNotIn('cost_price_minor', result)
        self.assertNotIn('internal_supplier_notes', result)
        self.assertNotIn('cost_price_minor', result['variants'][0])
        self.assertNotIn('price_minor', result['variants'][0])

    def test_partner_catalog_price_projection_does_not_claim_tax_or_payment(self):
        result = partner_catalog_price_view({
            'unit_price_minor': 12000, 'currency': 'EUR', 'tax_status': 'calculated', 'checkout_enabled': True,
        })
        self.assertEqual(result['tax_status'], 'not_calculated')
        self.assertFalse(result['checkout_enabled'])

    def test_partner_order_projection_excludes_customer_and_provider_private_fields(self):
        result = partner_order_view({
            'id': 'order-1', 'order_no': 'SO-1', 'dealer_org_id': 'org-1', 'customer_id': 'customer-secret',
            'payment_intent': 'provider-secret', 'payment_id': 'payment-secret', 'shipping_address': {'line1': 'private'},
            'payment_status': 'paid', 'fulfilment_status': 'shipped', 'currency': 'EUR', 'total_minor': 12500,
            'items': [{'title': 'Tool', 'sku': 'TOOL-1', 'quantity': 2, 'price_minor': 6250,
                'price_rule_id': 'internal-rule', 'price_source': 'tier', 'product_id': 'private-product-id'}],
        })
        self.assertEqual(result['payment_status'], 'paid')
        self.assertEqual(result['items'][0]['quantity'], 2)
        self.assertNotIn('customer_id', result)
        self.assertNotIn('dealer_org_id', result)
        self.assertNotIn('payment_intent', result)
        self.assertNotIn('payment_id', result)
        self.assertNotIn('shipping_address', result)
        self.assertNotIn('price_rule_id', result['items'][0])
        self.assertNotIn('price_source', result['items'][0])
        self.assertNotIn('product_id', result['items'][0])


if __name__ == '__main__':
    unittest.main()
