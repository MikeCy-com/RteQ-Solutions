"""Schema, approval and version lifecycle checks for internal Sales quote drafts."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import asyncio

import sales_quotes as sales_quote_service
from sales_quotes import (
    QuoteAlternative, QuoteDecision, QuoteInput, QuoteLine, QuotePublicDecision, QuoteUpdate,
    build_sales_order_document, decision_status, sales_order_scope,
    public_quote_view, quote_needs_approval, quote_status,
    quote_net_subtotal, quote_response_filter, quote_token_expiry, validate_decision,
    validate_quote_product_channel, validate_partner_quote_product_channel,
)
from email_tokens import email_action_token_digest


def valid_quote(**overrides):
    values = {
        'customer_id': 'customer-1',
        'title': 'Workshop equipment proposal',
        'lines': [{'product_id': 'product-1', 'quantity': 2}],
    }
    values.update(overrides)
    return values


def test_quote_must_link_customer_or_opportunity():
    with pytest.raises(ValidationError):
        QuoteInput(title='Workshop proposal', lines=[{'product_id': 'product-1', 'quantity': 1}])
    assert QuoteInput(**valid_quote(opportunity_id='opportunity-1')).opportunity_id == 'opportunity-1'


def test_partner_quote_links_only_to_an_organization():
    quote = QuoteInput(**valid_quote(customer_id=None, partner_organization_id='org-1'))
    assert quote.partner_organization_id == 'org-1'
    with pytest.raises(ValidationError):
        QuoteInput(**valid_quote(partner_organization_id='org-1'))


def test_partner_quote_product_must_be_approved_and_dealer_enabled():
    validate_partner_quote_product_channel(
        {'id': 'product-1', 'channels': ['dealer']}, ['product-1'],
    )
    with pytest.raises(HTTPException) as error:
        validate_partner_quote_product_channel(
            {'id': 'product-2', 'channels': ['dealer']}, ['product-1'],
        )
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        validate_partner_quote_product_channel(
            {'id': 'product-1', 'channels': ['staff']}, ['product-1'],
        )
    assert error.value.status_code == 422


@pytest.mark.parametrize('payload', [
    {'product_id': '', 'quantity': 1},
    {'product_id': 'product-1', 'quantity': 0},
    {'product_id': 'product-1', 'quantity': 10001},
    {'product_id': 'product-1', 'quantity': 1, 'unit_price_minor': -1},
])
def test_quote_lines_reject_invalid_product_quantities_and_prices(payload):
    with pytest.raises(ValidationError):
        QuoteLine(**payload)


def test_quote_requires_at_least_one_line_and_a_related_record():
    with pytest.raises(ValidationError):
        QuoteInput(**valid_quote(lines=[]))
    with pytest.raises(ValidationError):
        QuoteInput(**valid_quote(customer_id=None))


def test_quote_captures_commercial_terms_and_internal_notes():
    quote = QuoteInput(**valid_quote(
        payment_terms='50% deposit', delivery_terms='Dispatch after confirmation',
        warranty_terms='Two year supplier warranty', license_terms='One year updates',
        internal_notes='Verify stock before sending',
    ))

    assert quote.payment_terms == '50% deposit'
    assert quote.delivery_terms == 'Dispatch after confirmation'
    assert quote.warranty_terms == 'Two year supplier warranty'
    assert quote.license_terms == 'One year updates'
    assert quote.internal_notes == 'Verify stock before sending'


def test_quote_contact_language_is_limited_to_supported_email_languages():
    assert QuoteInput(**valid_quote(contact_language='el')).contact_language == 'el'
    with pytest.raises(ValidationError):
        QuoteInput(**valid_quote(contact_language='fr'))


def test_quote_update_requires_revision_for_optimistic_locking():
    with pytest.raises(ValidationError):
        QuoteUpdate(**valid_quote())
    assert QuoteUpdate(**valid_quote(revision=3)).revision == 3


def test_only_changed_negotiated_prices_enter_approval():
    assert quote_status(False) == 'draft'
    assert quote_status(True) == 'pending_approval'


def test_quote_discount_is_bounded_by_the_pre_tax_subtotal():
    quote = QuoteInput(**valid_quote(discount_minor=250))
    assert quote.discount_minor == 250
    assert quote_net_subtotal(1000, quote.discount_minor) == 750
    assert quote_net_subtotal(1000, 1000) == 0
    with pytest.raises(HTTPException) as error:
        quote_net_subtotal(1000, 1001)
    assert error.value.status_code == 422


def test_quote_with_any_discount_enters_independent_manager_approval():
    assert quote_status(False, discount_minor=1) == 'pending_approval'
    assert quote_status(False, discount_minor=0) == 'draft'


def test_optional_quote_alternatives_have_separate_packages_and_may_not_be_empty():
    option = QuoteAlternative(title='Premium option', discount_minor=100,
                              lines=[{'product_id': 'product-2', 'quantity': 1}])
    quote = QuoteInput(**valid_quote(alternatives=[option.model_dump()]))
    assert quote.alternatives[0].title == 'Premium option'
    assert quote.alternatives[0].lines[0].product_id == 'product-2'
    with pytest.raises(ValidationError):
        QuoteAlternative(title='No lines', lines=[])


@pytest.mark.parametrize(('decision', 'expected'), [('approve', 'approved'), ('reject', 'rejected')])
def test_decision_status(decision, expected):
    assert decision_status(decision) == expected
    assert QuoteDecision(decision=decision, reason='Price requires correction' if decision == 'reject' else '').decision == decision


def test_rejection_requires_a_reason():
    with pytest.raises(ValidationError):
        QuoteDecision(decision='reject', reason='  ')
    assert QuoteDecision(decision='reject', reason='Incorrect price').reason == 'Incorrect price'


def test_quote_creator_cannot_approve_own_negotiated_price():
    with pytest.raises(HTTPException) as error:
        validate_decision('manager-1', 'manager-1')
    assert error.value.status_code == 409
    validate_decision('manager-2', 'manager-1')


def test_quote_product_must_be_enabled_for_staff_channel_but_legacy_products_remain_usable():
    validate_quote_product_channel({'channels': ['website', 'staff']})
    validate_quote_product_channel({})
    with pytest.raises(HTTPException) as error:
        validate_quote_product_channel({'channels': ['website', 'dealer']})
    assert error.value.status_code == 422
    with pytest.raises(HTTPException):
        validate_quote_product_channel({'channels': 'website'})


def test_only_reviewed_pricing_can_be_sent_to_a_customer():
    assert not quote_needs_approval({'discount_minor': 0, 'lines': [{'price_source': 'catalog'}]})
    assert quote_needs_approval({'discount_minor': 1, 'lines': []})
    assert quote_needs_approval({'discount_minor': 0, 'lines': [{'approval_required': True}]})
    assert quote_needs_approval({'discount_minor': 0, 'lines': [], 'alternatives': [
        {'discount_minor': 1, 'lines': []},
    ]})


def test_quote_response_token_expires_at_end_of_validity_date():
    assert quote_token_expiry('2026-10-23') == '2026-10-24T00:00:00+00:00'


@pytest.mark.parametrize('response_status', ['pending', 'accepted', 'declined'])
def test_quote_response_filter_accepts_only_customer_response_states(response_status):
    assert quote_response_filter(response_status) == {'customer_response_status': response_status}
    assert quote_response_filter('') == {}
    with pytest.raises(HTTPException) as error:
        quote_response_filter('queued')
    assert error.value.status_code == 422


def test_public_quote_view_excludes_staff_and_database_fields():
    result = public_quote_view({
        'id': 'private-quote-id', 'title': 'Workshop proposal', 'company_name': 'Example Ltd',
        'customer_id': 'private-customer-id', 'contact_email': 'buyer@example.test',
        'internal_notes': 'Call before sending', 'created_by': 'staff-1',
        'status': 'approved', 'decision_reason': 'Manager approved',
        'valid_until': '2026-10-31', 'currency': 'EUR', 'subtotal_minor': 2000,
        'discount_minor': 0, 'net_subtotal_minor': 2000,
        'lines': [{'product_id': 'private-product-id', 'title': 'Workshop tool', 'sku': 'SECRET-SKU',
                   'quantity': 2, 'unit_price_minor': 1000, 'subtotal_minor': 2000}],
        'alternatives': [{'id': 'opaque-option-id', 'title': 'Premium package',
            'lines': [{'product_id': 'private-alternative-product', 'title': 'Premium tool',
                      'sku': 'PRIVATE', 'quantity': 1, 'unit_price_minor': 3000,
                      'subtotal_minor': 3000}], 'subtotal_minor': 3000,
            'discount_minor': 0, 'net_subtotal_minor': 3000}],
    })
    assert result['company_name'] == 'Example Ltd'
    assert result['lines'][0] == {
        'title': 'Workshop tool', 'quantity': 2,
        'unit_price_minor': 1000, 'subtotal_minor': 2000,
    }
    assert not {'id', 'customer_id', 'contact_email', 'internal_notes', 'created_by'} & result.keys()
    assert not {'product_id', 'sku'} & result['lines'][0].keys()
    assert result['alternatives'][0]['id'] == 'opaque-option-id'
    assert 'product_id' not in result['alternatives'][0]['lines'][0]
    assert result['tax_status'] == 'pending_review'


def test_public_quote_acceptance_requires_tax_review_acknowledgment():
    with pytest.raises(ValidationError):
        QuotePublicDecision(token='x' * 40, decision='accept')
    accepted = QuotePublicDecision(token='x' * 40, decision='accept', acknowledges_tax_pending=True)
    declined = QuotePublicDecision(token='x' * 40, decision='decline')
    assert accepted.acknowledges_tax_pending is True
    assert declined.decision == 'decline'
    assert accepted.selected_option_id is None


def accepted_quote(**overrides):
    quote = {
        'id': 'quote-1', 'version': 3, 'customer_id': 'customer-1',
        'opportunity_id': 'opportunity-1', 'owner_user_id': 'sales-1',
        'created_by': 'sales-1', 'customer_response_status': 'accepted',
        'customer_acknowledged_tax_pending': True, 'customer_responded_at': '2026-10-24T10:00:00+00:00',
        'contact_name': 'Buyer', 'contact_email': 'buyer@example.test', 'company_name': 'Example Ltd',
        'title': 'Workshop proposal', 'currency': 'EUR', 'subtotal_minor': 24000,
        'discount_minor': 1000, 'net_subtotal_minor': 23000, 'tax_minor': None,
        'amount_total_minor': None, 'payment_terms': 'Due after tax confirmation',
        'delivery_terms': 'Dispatch after confirmation', 'warranty_terms': 'Two years',
        'license_terms': 'One year', 'internal_notes': 'Private note',
        'lines': [{'product_id': 'product-1', 'variant_id': 'variant-1',
                   'title': 'Workshop tool', 'sku': 'TOOL-1', 'quantity': 2,
                   'unit_price_minor': 12000, 'subtotal_minor': 24000,
                   'price_source': 'catalog', 'price_rule_id': 'private-rule'}],
        'alternatives': [{'title': 'Unselected option', 'lines': []}],
    }
    quote.update(overrides)
    return quote


def test_accepted_quote_creates_only_a_pending_tax_order_snapshot():
    order = build_sales_order_document(accepted_quote())

    assert order['source_quote_id'] == 'quote-1'
    assert order['source_quote_version'] == 3
    assert order['order_no'] == 'SO-QUOTE-1'
    assert order['status'] == 'pending_tax_review'
    assert order['tax_status'] == 'pending_review'
    assert order['payment_status'] == 'not_requested'
    assert order['fulfillment_status'] == 'blocked_pending_tax_review'
    assert order['financial_posting_status'] == 'not_posted'
    assert order['subtotal_minor'] == 24000
    assert order['discount_minor'] == 1000
    assert order['net_subtotal_minor'] == 23000
    assert order['tax_minor'] is None and order['amount_total_minor'] is None
    assert order['lines'][0]['product_id'] == 'product-1'
    assert 'internal_notes' not in order
    assert 'alternatives' not in order


def test_accepted_partner_quote_keeps_organization_on_pending_tax_order():
    order = build_sales_order_document(accepted_quote(
        customer_id=None, opportunity_id=None, partner_organization_id='org-partner-1',
    ))
    assert order['partner_organization_id'] == 'org-partner-1'
    assert order['customer_id'] is None
    assert order['payment_status'] == 'not_requested'
    assert order['tax_status'] == 'pending_review'
    assert order['fulfillment_status'] == 'blocked_pending_tax_review'


def test_accepted_alternative_creates_order_snapshot_for_selected_package():
    quote = accepted_quote(
        customer_selected_option_id='option-premium',
        customer_selected_option_title='Premium package',
        alternatives=[{'id': 'option-premium', 'title': 'Premium package',
            'lines': [{'product_id': 'premium-product', 'title': 'Premium tool',
                'sku': 'PREMIUM', 'quantity': 1, 'unit_price_minor': 45000,
                'subtotal_minor': 45000, 'price_source': 'catalog'}],
            'subtotal_minor': 45000, 'discount_minor': 5000,
            'net_subtotal_minor': 40000}],
    )

    order = build_sales_order_document(quote)

    assert order['source_quote_option_id'] == 'option-premium'
    assert order['source_quote_option_title'] == 'Premium package'
    assert order['lines'][0]['product_id'] == 'premium-product'
    assert order['subtotal_minor'] == 45000
    assert order['discount_minor'] == 5000
    assert order['net_subtotal_minor'] == 40000


@pytest.mark.parametrize('overrides', [
    {'customer_response_status': 'pending'},
    {'customer_acknowledged_tax_pending': False},
])
def test_order_snapshot_requires_customer_acceptance_and_tax_acknowledgment(overrides):
    with pytest.raises(HTTPException) as error:
        build_sales_order_document(accepted_quote(**overrides))
    assert error.value.status_code == 409


def test_sales_order_scope_is_manager_wide_and_representative_owned():
    assert asyncio.run(sales_order_scope({'id': 'manager-1', 'roles': ['sales_manager']})) == {}
    assert asyncio.run(sales_order_scope({'id': 'rep-1', 'roles': ['sales_rep']})) == {'owner_user_id': 'rep-1'}
    with pytest.raises(HTTPException) as error:
        asyncio.run(sales_order_scope({'id': 'marketing-1', 'roles': ['marketing'],
                                       'grants': ['sales.quotes.view']}))
    assert error.value.status_code == 403


class FakeCollection:
    def __init__(self, rows=()):
        self.rows = {row['id']: deepcopy(row) for row in rows}

    async def find_one(self, query, projection=None):
        for row in self.rows.values():
            if self._matches(row, query):
                return deepcopy(row)
        return None

    async def update_one(self, query, update, upsert=False):
        existing = next((row for row in self.rows.values() if self._matches(row, query)), None)
        if existing is None:
            if not upsert:
                return SimpleNamespace(modified_count=0, upserted_id=None)
            row = deepcopy(update.get('$setOnInsert', {}))
            self.rows[row['id']] = row
            return SimpleNamespace(modified_count=0, upserted_id=row['id'])
        before = deepcopy(existing)
        existing.update(deepcopy(update.get('$set', {})))
        for key in update.get('$unset', {}):
            existing.pop(key, None)
        return SimpleNamespace(modified_count=int(before != existing), upserted_id=None)

    @classmethod
    def _matches(cls, row, query):
        for key, expected in query.items():
            if key == '$or':
                if not any(cls._matches(row, branch) for branch in expected):
                    return False
                continue
            if key == '$and':
                if not all(cls._matches(row, branch) for branch in expected):
                    return False
                continue
            actual = row.get(key)
            if isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == '$in' and actual not in value:
                        return False
                    if operator == '$gt' and (actual is None or actual <= value):
                        return False
                    if operator == '$ne' and actual == value:
                        return False
            elif actual != expected:
                return False
        return True


def test_customer_quote_acceptance_and_retry_are_idempotent(monkeypatch):
    token = 'customer-response-token-' + 'a' * 40
    quote = accepted_quote(
        status='approved',
        customer_response_status='pending', customer_acknowledged_tax_pending=False,
        delivery_status='sent', customer_response_token_hash=email_action_token_digest(token),
        customer_response_token_expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
    )
    quotes = FakeCollection([quote])
    orders = FakeCollection()
    monkeypatch.setattr(sales_quote_service, 'db', SimpleNamespace(sales_quotes=quotes, sales_orders=orders))
    async def no_op(*args, **kwargs):
        return None
    monkeypatch.setattr(sales_quote_service, 'rate_limit', no_op)
    monkeypatch.setattr(sales_quote_service, 'audit', no_op)
    request = SimpleNamespace(client=SimpleNamespace(host='203.0.113.10'))
    body = QuotePublicDecision(token=token, decision='accept', selected_option_id='main',
        acknowledges_tax_pending=True)

    first = asyncio.run(sales_quote_service.public_quote_respond(body, request))
    replay = asyncio.run(sales_quote_service.public_quote_respond(body, request))

    assert first['order_created'] is True
    assert replay['order_created'] is True
    assert first['order_status'] == 'pending_tax_review'
    assert first['payment_requested'] is False
    assert first['invoice_issued'] is False
    assert first['fulfillment_started'] is False
    assert len(orders.rows) == 1
    saved_quote = next(iter(quotes.rows.values()))
    assert saved_quote['order_conversion_status'] == 'created'
    assert saved_quote['sales_order_id'] == next(iter(orders.rows.values()))['id']

    conflicting_response = QuotePublicDecision(token=token, decision='decline')
    with pytest.raises(HTTPException) as error:
        asyncio.run(sales_quote_service.public_quote_respond(conflicting_response, request))
    assert error.value.status_code == 409


def test_customer_must_select_a_valid_package_and_replay_same_choice(monkeypatch):
    token = 'customer-response-token-' + 'b' * 40
    quote = accepted_quote(
        status='approved', customer_response_status='pending',
        customer_acknowledged_tax_pending=False, delivery_status='sent',
        customer_response_token_hash=email_action_token_digest(token),
        customer_response_token_expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        alternatives=[{'id': 'option-basic', 'title': 'Basic package',
            'lines': [{'product_id': 'basic-product', 'title': 'Basic tool',
                'quantity': 1, 'unit_price_minor': 10000, 'subtotal_minor': 10000}],
            'subtotal_minor': 10000, 'discount_minor': 0, 'net_subtotal_minor': 10000}],
    )
    quotes = FakeCollection([quote])
    orders = FakeCollection()
    monkeypatch.setattr(sales_quote_service, 'db', SimpleNamespace(sales_quotes=quotes, sales_orders=orders))
    async def no_op(*args, **kwargs):
        return None
    monkeypatch.setattr(sales_quote_service, 'rate_limit', no_op)
    monkeypatch.setattr(sales_quote_service, 'audit', no_op)
    request = SimpleNamespace(client=SimpleNamespace(host='203.0.113.10'))

    with pytest.raises(HTTPException) as missing:
        asyncio.run(sales_quote_service.public_quote_respond(
            QuotePublicDecision(token=token, decision='accept', acknowledges_tax_pending=True), request))
    assert missing.value.status_code == 422
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(sales_quote_service.public_quote_respond(
            QuotePublicDecision(token=token, decision='accept', selected_option_id='unknown',
                acknowledges_tax_pending=True), request))
    assert invalid.value.status_code == 422
    assert next(iter(quotes.rows.values()))['customer_response_status'] == 'pending'

    body = QuotePublicDecision(token=token, decision='accept', selected_option_id='option-basic',
        acknowledges_tax_pending=True)
    first = asyncio.run(sales_quote_service.public_quote_respond(body, request))
    replay = asyncio.run(sales_quote_service.public_quote_respond(body, request))
    assert first['order_created'] is True
    assert replay['order_created'] is True
    order = next(iter(orders.rows.values()))
    assert order['source_quote_option_id'] == 'option-basic'
    assert order['lines'][0]['product_id'] == 'basic-product'
    assert order['net_subtotal_minor'] == 10000

    changed_choice = QuotePublicDecision(token=token, decision='accept', selected_option_id='main',
        acknowledges_tax_pending=True)
    with pytest.raises(HTTPException) as conflict:
        asyncio.run(sales_quote_service.public_quote_respond(changed_choice, request))
    assert conflict.value.status_code == 409
