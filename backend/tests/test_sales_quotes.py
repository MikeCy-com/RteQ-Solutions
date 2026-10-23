"""Schema, approval and version lifecycle checks for internal Sales quote drafts."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from sales_quotes import (
    QuoteAlternative, QuoteDecision, QuoteInput, QuoteLine, QuotePublicDecision, QuoteUpdate,
    decision_status, public_quote_view, quote_needs_approval, quote_status,
    quote_net_subtotal, quote_token_expiry, validate_decision,
    validate_quote_product_channel,
)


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
    })
    assert result['company_name'] == 'Example Ltd'
    assert result['lines'][0] == {
        'title': 'Workshop tool', 'quantity': 2,
        'unit_price_minor': 1000, 'subtotal_minor': 2000,
    }
    assert not {'id', 'customer_id', 'contact_email', 'internal_notes', 'created_by'} & result.keys()
    assert not {'product_id', 'sku'} & result['lines'][0].keys()
    assert result['tax_status'] == 'pending_review'


def test_public_quote_acceptance_requires_tax_review_acknowledgment():
    with pytest.raises(ValidationError):
        QuotePublicDecision(token='x' * 40, decision='accept')
    accepted = QuotePublicDecision(token='x' * 40, decision='accept', acknowledges_tax_pending=True)
    declined = QuotePublicDecision(token='x' * 40, decision='decline')
    assert accepted.acknowledges_tax_pending is True
    assert declined.decision == 'decline'
