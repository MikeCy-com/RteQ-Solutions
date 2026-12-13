import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:27017")
os.environ.setdefault("DB_NAME", "rteq_online_quote_unit_tests")
os.environ.setdefault("APP_ORIGIN", "http://localhost")
os.environ.setdefault("ENCRYPTION_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import payments
import shop_pricing
from fastapi import HTTPException
from payments import Cart, CartItem, quote, quote_items


def run_immediate_coroutine(coroutine):
    """Run async quote logic against fakes that never perform I/O."""
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("Fake payment dependencies unexpectedly yielded")


class Products:
    def __init__(self, row):
        self.row = row
        self.queries = []

    async def find_one(self, query, projection):
        self.queries.append((query, projection))
        return self.row


class AsyncRows:
    def __init__(self, rows):
        self.rows = iter(rows)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self.rows)
        except StopIteration:
            raise StopAsyncIteration


class OnlineQuotePricingTests(unittest.TestCase):
    def test_hosted_checkout_response_is_bound_to_provider_id_and_mode(self):
        order = {'id': 'order-1', 'provider': 'stripe', 'livemode': False}
        session = {'session_id': 'cs_test_valid123', 'checkout_url': 'https://checkout.stripe.com/c/pay/valid', 'livemode': False}
        self.assertEqual(payments._shop_checkout_response(order, session), {
            'order_id': 'order-1', 'session_id': 'cs_test_valid123',
            'checkout_url': 'https://checkout.stripe.com/c/pay/valid',
        })
        for change in (
            {'livemode': True}, {'livemode': 0}, {'livemode': None},
            {'session_id': 'bad'}, {'session_id': None},
            {'checkout_url': 'https://checkout.stripe.com.evil.example/pay'},
            {'checkout_url': 'https://user@checkout.stripe.com/pay'},
            {'checkout_url': 'https://checkout.stripe.com:444/pay'},
            {'checkout_url': 'http://checkout.stripe.com/pay'},
            {'checkout_url': 123},
            {'checkout_url': 'https://checkout.stripe.com/\nredirect'},
        ):
            with self.subTest(change=change):
                self.assertIsNone(payments._shop_checkout_response(order, {**session, **change}))
        self.assertIsNone(payments._shop_checkout_response(order, None))

    def test_revolut_session_uses_its_own_host_and_uuid(self):
        order = {'id': 'order-2', 'provider': 'revolut', 'livemode': False}
        session = {'session_id': '12345678-1234-4234-8234-123456789012',
                   'checkout_url': 'https://sandbox-checkout.revolut.com/pay', 'livemode': False}
        self.assertEqual(payments._shop_checkout_response(order, session)['order_id'], 'order-2')
        self.assertIsNone(payments._shop_checkout_response(order, {**session, 'session_id': 'cs_test_valid'}))
        self.assertIsNone(payments._shop_checkout_response(order, {**session, 'checkout_url': 'https://checkout.stripe.com/pay'}))

    def test_idempotent_checkout_does_not_redirect_closed_or_review_orders(self):
        order = {'id': 'order-1', 'provider': 'stripe', 'livemode': False,
                 'payment_status': 'pending', 'status': 'initiated', 'request_hash': 'hash',
                 'checkout_url': 'https://checkout.stripe.com/pay', 'provider_session_id': 'cs_test_valid'}
        self.assertEqual(payments._replay_shop_checkout(order, 'hash')['order_id'], 'order-1')
        for change, code in (
            ({'payment_status': 'paid'}, 'CHECKOUT_CLOSED'),
            ({'payment_status': 'expired'}, 'CHECKOUT_CLOSED'),
            ({'status': 'review_required'}, 'CHECKOUT_REVIEW_REQUIRED'),
            ({'status': 'setup_required'}, 'CHECKOUT_REVIEW_REQUIRED'),
            ({'checkout_url': 'https://evil.example/pay'}, 'CHECKOUT_REVIEW_REQUIRED'),
            ({'checkout_url': None}, 'CHECKOUT_PENDING'),
            ({'request_hash': 'other'}, 'IDEMPOTENCY_CONFLICT'),
        ):
            with self.subTest(change=change):
                with self.assertRaises(HTTPException) as caught:
                    payments._replay_shop_checkout({**order, **change}, 'hash')
                self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(caught.exception.detail['code'], code)

    def test_concurrent_checkout_insert_replays_winner_without_provider_call(self):
        from pymongo.errors import DuplicateKeyError
        import hashlib
        import json
        body = Cart(items=[CartItem(product_id='product-1', quantity=1)])
        request_hash = hashlib.sha256(json.dumps(body.model_dump(include={'items','coupon_code'}), sort_keys=True).encode()).hexdigest()
        winner = {'id': 'winner', 'provider': 'stripe', 'livemode': False,
                  'payment_status': 'pending', 'status': 'initiated', 'request_hash': request_hash,
                  'checkout_url': 'https://checkout.stripe.com/pay', 'provider_session_id': 'cs_test_winner'}
        class Orders:
            reads = 0
            async def find_one(self, query, projection):
                self.reads += 1
                return None if self.reads == 1 else winner
            async def insert_one(self, row):
                raise DuplicateKeyError('concurrent checkout')
        class Settings:
            async def find_one(self, query, projection):
                return {'enabled': True, 'active_provider': 'stripe', 'tax_mode': 'calc_only'}
        class Provider:
            id = 'stripe'
            def is_live(self):
                return False
            async def checkout(self, *args):
                raise AssertionError('duplicate provider call')
        async def context(user, selected=None):
            self.assertIsNone(selected)
            return 'customer-1', {}, None, 'individual'
        async def quote_lines(*args):
            return [{'price_minor': 100, 'quantity': 1, 'currency': 'EUR', 'product_type': 'digital'}]
        async def coupon(lines, *args):
            return lines, {}
        async def no_rate_limit(*args):
            pass
        with patch.object(payments, 'db', SimpleNamespace(checkout_orders=Orders(), payment_settings=Settings())), \
             patch.object(payments, 'gateway', lambda _: Provider()), \
             patch.object(payments, 'checkout_customer_context', context), \
             patch.object(payments, 'quote_items', quote_lines), \
             patch.object(payments, 'apply_coupon', coupon), \
             patch.object(payments, 'rate_limit', no_rate_limit):
            result = run_immediate_coroutine(payments.checkout(body, {'id': 'user-1'}, 'retry-key-1'))
        self.assertEqual(result['order_id'], 'winner')

    def test_uncertain_provider_failure_keeps_order_for_reconciliation(self):
        class Orders:
            async def find_one(self, query, projection):
                return None
            async def update_one(self, query, update):
                updates.append((query, update))
        class Settings:
            async def find_one(self, query, projection):
                return {'enabled': True, 'active_provider': 'stripe', 'tax_mode': 'calc_only'}
        class Provider:
            id = 'stripe'
            def is_live(self):
                return False
            async def checkout(self, *args):
                raise payments.PaymentProviderError('response lost')
        async def context(user, selected=None):
            self.assertEqual(selected, 'customer-1')
            return 'customer-1', {}, None, 'individual'
        async def quote_lines(*args):
            return [{'price_minor': 100, 'quantity': 1, 'currency': 'EUR', 'product_type': 'digital'}]
        async def coupon(lines, *args):
            return lines, {}
        async def create(order, user):
            orders.append(order)
        async def no_rate_limit(*args):
            pass
        async def unexpected_release(*args, **kwargs):
            raise AssertionError('Do not release reservations on uncertain provider outcomes')
        orders, updates = [], []
        with patch.object(payments, 'db', SimpleNamespace(checkout_orders=Orders(), payment_settings=Settings())), \
             patch.object(payments, 'gateway', lambda _: Provider()), \
             patch.object(payments, 'checkout_customer_context', context), \
             patch.object(payments, 'quote_items', quote_lines), \
             patch.object(payments, 'apply_coupon', coupon), \
             patch.object(payments, '_create_checkout_order', create), \
             patch.object(payments, 'set_claim_status', unexpected_release), \
             patch.object(payments, 'rate_limit', no_rate_limit):
            with self.assertRaises(HTTPException) as caught:
                run_immediate_coroutine(payments.checkout(
                    Cart(customer_id='customer-1', items=[CartItem(product_id='product-1', quantity=1)]),
                    {'id': 'user-1'}, 'retry-key-1'))
        self.assertEqual(caught.exception.detail['code'], 'CHECKOUT_REVIEW_REQUIRED')
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]['customer_id'], 'customer-1')
        self.assertEqual(updates, [
            ({'id': orders[0]['id'], 'payment_status': 'pending'},
             {'$set': {'status': 'review_required', 'provider_error_code': 'PROVIDER_REQUEST_UNCERTAIN'}}),
        ])

    def test_shipping_quote_requires_explicit_rate_and_matches_country_currency(self):
        methods = [
            {'id': 'standard', 'enabled': True, 'countries': ['CY'], 'rate_currency': 'EUR',
             'flat_rate_minor': 500, 'free_shipping_from_minor': 10000},
            {'id': 'free', 'enabled': True, 'countries': ['CY'], 'rate_currency': 'EUR',
             'flat_rate_minor': 0},
            {'id': 'unpriced', 'enabled': True, 'countries': ['CY'], 'rate_currency': 'EUR'},
            {'id': 'wrong-country', 'enabled': True, 'countries': ['GR'], 'rate_currency': 'EUR', 'flat_rate_minor': 100},
            {'id': 'wrong-currency', 'enabled': True, 'countries': ['CY'], 'rate_currency': 'USD', 'flat_rate_minor': 100},
            {'id': 'disabled', 'enabled': False, 'countries': ['CY'], 'rate_currency': 'EUR', 'flat_rate_minor': 100},
            {'id': 'invalid', 'enabled': True, 'countries': ['CY'], 'rate_currency': 'EUR', 'flat_rate_minor': True},
        ]
        options = payments.shipping_rate_options({'shipping_methods': methods}, 'CY', 'EUR', 9999)
        self.assertEqual([(x['id'], x['shipping_minor']) for x in options], [('free', 0), ('standard', 500)])
        options = payments.shipping_rate_options({'shipping_methods': methods}, 'CY', 'EUR', 10000)
        self.assertEqual([(x['id'], x['shipping_minor']) for x in options], [('free', 0), ('standard', 0)])
        self.assertTrue(all(x['tax_status'] == 'pending_review' for x in options))

    def test_shipping_selection_rejects_stale_and_modified_quotes(self):
        settings = {'revision': 7, 'shipping_methods': [{'id': 'courier', 'enabled': True,
            'countries': ['CY'], 'rate_currency': 'EUR', 'flat_rate_minor': 500}]}
        values = {'items': [{'product_id': 'product', 'quantity': 1}], 'shipping_country': 'CY',
            'shipping_method_id': 'courier', 'shipping_quote_minor': 500, 'shipping_settings_revision': 7}
        selected = payments.select_shipping_rate(Cart(**values), settings, 'eur', 1000)
        self.assertEqual(selected['shipping_minor'], 500)
        self.assertEqual(selected['destination_country'], 'CY')
        for change in ({'shipping_quote_minor': 0}, {'shipping_settings_revision': 6}, {'shipping_country': 'GR'}):
            with self.assertRaises(HTTPException) as error:
                payments.select_shipping_rate(Cart(**{**values, **change}), settings, 'eur', 1000)
            self.assertEqual(error.exception.detail['code'], 'SHIPPING_QUOTE_CHANGED')

    def test_finance_keeps_shipping_outside_merchandise_stock_lines(self):
        from shop_finance import invoice_draft_lines
        order = {'currency': 'eur', 'shipping_minor': 500,
            'shipping_quote': {'shipping_minor': 500, 'currency': 'EUR', 'name_en': 'Courier'},
            'items': [{'title': 'Tool', 'price_minor': 1000, 'quantity': 1, 'currency': 'EUR'}],
            'payment_evidence': {'net_minor': 1500}}
        lines = invoice_draft_lines(order)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1]['line_type'], 'shipping')
        self.assertEqual(lines[1]['subtotal_minor'], 500)
        self.assertIsNone(lines[1]['tax_minor'])

    def test_physical_checkout_destinations_use_only_enabled_shipping_methods(self):
        countries = payments.checkout_shipping_countries({'shipping_methods': [
            {'enabled': False, 'countries': ['US']},
            {'enabled': True, 'countries': ['cy', 'GR', 'CY', 'bad', 12]},
            {'enabled': True, 'countries': ['GB']},
        ]})

        self.assertEqual(countries, ['CY', 'GB', 'GR'])

    def test_checkout_shipping_address_requires_verified_shipping_details_and_allowed_country(self):
        session = {'shipping_details': {'name': 'Customer Name', 'address': {
            'line1': '1 Example Street', 'line2': 'Unit 4', 'city': 'Limassol', 'state': 'Limassol',
            'postal_code': '3000', 'country': 'CY',
        }}}

        address = payments.verified_checkout_shipping_address(session, ['CY', 'GR'])

        self.assertEqual(address, {
            'name': 'Customer Name', 'line1': '1 Example Street', 'line2': 'Unit 4',
            'city': 'Limassol', 'region': 'Limassol', 'postal_code': '3000',
            'country': 'CY', 'country_code': 'CY',
        })
        self.assertIsNone(payments.verified_checkout_shipping_address({'customer_details': {
            'address': {'line1': 'Billing only', 'city': 'Limassol', 'postal_code': '3000', 'country': 'CY'},
        }}, ['CY']))
        self.assertIsNone(payments.verified_checkout_shipping_address(
            {'shipping_details': {'name': 'Customer Name', 'address': {**session['shipping_details']['address'], 'country': 'US'}}}, ['CY']))

    def test_checkout_shipping_address_accepts_provider_objects(self):
        class ProviderObject:
            def __init__(self, values):
                self.values = values

            def to_dict_recursive(self):
                return self.values

        session = ProviderObject({'shipping_details': ProviderObject({
            'name': 'Customer Name',
            'address': ProviderObject({'line1': '1 Example Street', 'city': 'Limassol',
                'postal_code': '3000', 'country': 'CY'}),
        })})

        address = payments.verified_checkout_shipping_address(session, ['CY'])

        self.assertEqual(address['country_code'], 'CY')
        self.assertEqual(address['line1'], '1 Example Street')

    def test_quote_uses_published_tool_setting_even_when_draft_type_changes(self):
        async def resolve(*args):
            return dict(unit_price_minor=1000, currency='EUR', rule_id=None, price_source='retail')

        for kind, flags, expected in [
            ('physical', {}, True),
            ('physical', {'requires_tool_registration': False}, False),
            ('accessory', {'requires_tool_registration': True}, False),
            ('support_license', {}, False),
        ]:
            with self.subTest(kind=kind, flags=flags):
                published = dict(title={'en': 'Test item'}, purchase_mode='purchase',
                                 price_minor=1000, product_type=kind, **flags)
                row = dict(id='reader', product_type='digital', publication=published)
                with patch.object(payments, 'db', SimpleNamespace(products=Products(row))), \
                     patch.object(payments, 'resolve_price', resolve):
                    lines = run_immediate_coroutine(quote_items([CartItem(product_id='reader', quantity=1)]))
                self.assertEqual(lines[0]['product_type'], kind)
                self.assertIs(lines[0]['requires_tool_registration'], expected)

    def test_quote_uses_shared_price_resolver_and_snapshots_applied_rule(self):
        row = {
            "id": "product-1",
            "publication": {
                "title": {"en": "Diagnostic tool", "el": "Διαγνωστικό εργαλείο"},
                "purchase_mode": "purchase", "price_minor": 10000, "currency": "EUR",
                "image": "/tool.png", "sku": "TOOL-1", "brand_id": "brand-1",
            },
            "category_ids": ["category-1"],
        }
        products = Products(row)
        calls = []

        async def resolve(product, variant, quantity, customer_id, dealer_org_id):
            calls.append((product, variant, quantity, customer_id, dealer_org_id))
            return {
                "unit_price_minor": 8500, "currency": "EUR",
                "rule_id": "dealer-rule-1", "price_source": "dealer",
            }

        with patch.object(payments, "db", SimpleNamespace(products=products)), patch.object(payments, "resolve_price", resolve):
            lines = run_immediate_coroutine(
                quote_items([CartItem(product_id="product-1", quantity=3)], "customer-1", "dealer-1")
            )

        self.assertEqual(lines[0]["price_minor"], 8500)
        self.assertEqual(lines[0]["currency"], "EUR")
        self.assertEqual(lines[0]["price_rule_id"], "dealer-rule-1")
        self.assertEqual(lines[0]["price_source"], "dealer")
        self.assertEqual(lines[0]["category_ids"], ["category-1"])
        self.assertEqual(calls[0][1:], (None, 3, "customer-1", "dealer-1"))
        self.assertIn("category_ids", products.queries[0][1])

    def test_enquiry_products_are_not_eligible_for_an_online_purchase_quote(self):
        products = Products({
            "id": "product-1",
            "publication": {
                "title": {"en": "Enquiry product"}, "purchase_mode": "enquire", "price_minor": 10000,
            },
        })

        with patch.object(payments, "db", SimpleNamespace(products=products)):
            with self.assertRaises(HTTPException) as caught:
                run_immediate_coroutine(quote_items([CartItem(product_id="product-1", quantity=1)]))

        self.assertEqual(caught.exception.status_code, 409)

    def test_public_quote_uses_resolved_price_without_exposing_rule_metadata(self):
        products = Products({
            "id": "product-1",
            "publication": {
                "title": {"en": "Diagnostic tool"}, "purchase_mode": "purchase",
                "price_minor": 10000, "currency": "EUR",
            },
        })

        async def resolve(product, variant, quantity, customer_id, dealer_org_id):
            return {
                "unit_price_minor": 9000, "currency": "EUR",
                "rule_id": "internal-rule-9", "price_source": "promotion",
            }

        with patch.object(payments, "db", SimpleNamespace(products=products)), patch.object(payments, "resolve_price", resolve):
            result = run_immediate_coroutine(quote(Cart(items=[CartItem(product_id="product-1", quantity=2)])))

        self.assertEqual(result["subtotal_minor"], 18000)
        self.assertEqual(result["currency"], "EUR")
        self.assertNotIn("price_rule_id", result["items"][0])
        self.assertNotIn("price_source", result["items"][0])

    def test_variant_quote_requires_a_selection_and_snapshots_the_selected_configuration(self):
        row = {
            "id": "product-1",
            "publication": {
                "title": {"en": "Diagnostic tool", "el": "Διαγνωστικό εργαλείο"},
                "purchase_mode": "purchase", "price_minor": 0, "currency": "EUR",
                "variants": [
                    {"id": "blue", "sku": "TOOL-BLUE", "name": {"en": "Blue", "el": "Μπλε"},
                     "attributes": {"colour": "Blue"}, "price_minor": 12000, "status": "active"},
                    {"id": "red", "sku": "TOOL-RED", "name": {"en": "Red", "el": "Κόκκινο"},
                     "attributes": {"colour": "Red"}, "price_minor": 15000, "status": "active"},
                    {"id": "old", "sku": "TOOL-OLD", "name": {"en": "Old"},
                     "attributes": {}, "price_minor": 9000, "status": "archived"},
                ],
            },
            "category_ids": ["category-1"],
        }
        products = Products(row)
        resolved_variants = []

        async def resolve(product, variant, quantity, customer_id, dealer_org_id):
            resolved_variants.append((variant["id"], quantity))
            return {
                "unit_price_minor": variant["price_minor"], "currency": "EUR",
                "rule_id": "variant-rule", "price_source": "retail",
            }

        with patch.object(payments, "db", SimpleNamespace(products=products)), patch.object(payments, "resolve_price", resolve):
            with self.assertRaises(HTTPException) as missing:
                run_immediate_coroutine(quote_items([CartItem(product_id="product-1", quantity=1)]))
            self.assertEqual(missing.exception.status_code, 422)

            with self.assertRaises(HTTPException) as archived:
                run_immediate_coroutine(quote_items([
                    CartItem(product_id="product-1", variant_id="old", quantity=1),
                ]))
            self.assertEqual(archived.exception.status_code, 409)

            result = run_immediate_coroutine(quote(Cart(items=[
                CartItem(product_id="product-1", variant_id="blue", quantity=2),
                CartItem(product_id="product-1", variant_id="red", quantity=1),
            ])))

        self.assertEqual(result["subtotal_minor"], 39000)
        self.assertEqual([item["variant_id"] for item in result["items"]], ["blue", "red"])
        self.assertEqual([item["variant_sku"] for item in result["items"]], ["TOOL-BLUE", "TOOL-RED"])
        self.assertEqual(result["items"][0]["variant_name"]["el"], "Μπλε")
        self.assertEqual(result["items"][1]["variant_attributes"], {"colour": "Red"})
        self.assertEqual(resolved_variants, [("blue", 2), ("red", 1)])
        self.assertNotIn("price_rule_id", result["items"][0])

    def test_duplicate_cart_line_is_rejected_for_the_same_variant_configuration(self):
        with patch.object(payments, "db", SimpleNamespace(products=Products(None))):
            with self.assertRaises(HTTPException) as caught:
                run_immediate_coroutine(quote_items([
                    CartItem(product_id="product-1", variant_id="blue", quantity=1),
                    CartItem(product_id="product-1", variant_id="blue", quantity=2),
                ]))

        self.assertEqual(caught.exception.status_code, 422)

    def test_customer_order_view_hides_internal_price_rule_metadata(self):
        rows = [{"id": "order-1", "items": [{
            "price_minor": 9000, "price_rule_id": "internal-rule-9", "price_source": "promotion",
        }]}]

        from types import SimpleNamespace
        import shop_policy

        async def scope(user, permission):
            assert permission == 'shop.orders.view'
            return {'customer_id': {'$in': ['customer-1']}}

        class Orders:
            def find(self, query, projection):
                assert query == {'customer_id': {'$in': ['customer-1']}}
                return self
            def sort(self, *args): return self
            def limit(self, *args): return self
            async def to_list(self, count): return rows

        with patch.object(shop_policy, "order_scope", scope), patch.object(payments, "db", SimpleNamespace(checkout_orders=Orders())):
            result = run_immediate_coroutine(payments.orders(user={"id": "customer-user", "roles": ["customer"]}))

        self.assertEqual(result[0]["items"][0]["price_minor"], 9000)
        self.assertNotIn("price_rule_id", result[0]["items"][0])
        self.assertNotIn("price_source", result[0]["items"][0])

    def test_shared_resolver_applies_customer_precedence_over_dealer_and_promotion(self):
        rules = [
            {"id": "dealer-rule", "scope": "dealer", "target_id": "dealer-1", "unit_price_minor": 8000},
            {"id": "promotion-rule", "scope": "promotion", "unit_price_minor": 7000},
            {"id": "customer-rule", "scope": "customer", "target_id": "customer-1", "unit_price_minor": 8500},
        ]
        for rule in rules:
            rule.update({
                "status": "active", "approved_by": "manager-1", "starts_at": "2020-01-01T00:00:00+00:00",
                "ends_at": "2030-01-01T00:00:00+00:00", "minimum_quantity": 1, "currency": "EUR",
                "product_id": "product-1", "category_id": None,
            })

        class ShopSettings:
            async def find_one(self, query, projection):
                return {"currency": "EUR", "price_precedence": ["customer", "dealer", "tier", "quantity", "promotion", "retail"]}

        class DealerTiers:
            async def distinct(self, field, query):
                return []

        class PriceRules:
            def find(self, query, projection):
                return AsyncRows(rules)

        with patch.object(shop_pricing, "db", SimpleNamespace(
            shop_settings=ShopSettings(), dealer_price_tiers=DealerTiers(), price_rules=PriceRules(),
        )):
            result = run_immediate_coroutine(shop_pricing.resolve_price(
                {"id": "product-1", "price_minor": 10000, "currency": "EUR", "category_ids": []},
                None, 2, "customer-1", "dealer-1",
            ))

        self.assertEqual(result["unit_price_minor"], 8500)
        self.assertEqual(result["subtotal_minor"], 17000)
        self.assertEqual(result["rule_id"], "customer-rule")
        self.assertEqual(result["price_source"], "customer")

    def test_shared_resolver_applies_the_active_partner_price_list(self):
        rule = {
            "id": "partner-tier-rule", "scope": "tier", "target_id": "tier-1", "unit_price_minor": 7600,
            "status": "active", "approved_by": "manager-1", "starts_at": "2020-01-01T00:00:00+00:00",
            "ends_at": "2030-01-01T00:00:00+00:00", "minimum_quantity": 1, "currency": "EUR",
            "product_id": "product-1", "category_id": None,
        }

        class ShopSettings:
            async def find_one(self, query, projection):
                return {"currency": "EUR", "price_precedence": ["customer", "dealer", "tier", "quantity", "promotion", "retail"]}

        class DealerTiers:
            async def distinct(self, field, query):
                return []

            async def find_one(self, query, projection):
                return {"id": "tier-1"} if query["id"] == "tier-1" and query["status"] == "active" else None

        class PartnerProfiles:
            async def find_one(self, query, projection):
                return {"status": "active", "price_list_id": "tier-1", "contract_starts_at": "2020-01-01T00:00:00+00:00",
                    "contract_ends_at": "2030-01-01T00:00:00+00:00"}

        class PriceRules:
            def find(self, query, projection):
                return AsyncRows([rule])

        with patch.object(shop_pricing, "db", SimpleNamespace(
            shop_settings=ShopSettings(), dealer_price_tiers=DealerTiers(),
            partner_profiles=PartnerProfiles(), price_rules=PriceRules(),
        )):
            result = run_immediate_coroutine(shop_pricing.resolve_price(
                {"id": "product-1", "price_minor": 10000, "currency": "EUR", "category_ids": []},
                None, 1, None, "dealer-1",
            ))

        self.assertEqual(result["unit_price_minor"], 7600)
        self.assertEqual(result["price_source"], "tier")
        self.assertEqual(result["rule_id"], "partner-tier-rule")

    def test_inactive_partner_profile_cannot_use_dealer_or_tier_rules(self):
        rules = []
        for rule_id, scope, target in (("dealer-rule", "dealer", "dealer-1"), ("tier-rule", "tier", "tier-1")):
            rules.append({
                "id": rule_id, "scope": scope, "target_id": target, "unit_price_minor": 7000,
                "status": "active", "approved_by": "manager-1", "starts_at": "2020-01-01T00:00:00+00:00",
                "ends_at": "2030-01-01T00:00:00+00:00", "minimum_quantity": 1, "currency": "EUR",
                "product_id": "product-1", "category_id": None,
            })

        class ShopSettings:
            async def find_one(self, query, projection):
                return {"currency": "EUR", "price_precedence": ["customer", "dealer", "tier", "quantity", "promotion", "retail"]}

        class DealerTiers:
            async def distinct(self, field, query):
                return []

            async def find_one(self, query, projection):
                return {"id": query["id"]}

        class PartnerProfiles:
            async def find_one(self, query, projection):
                return {"status": "suspended", "price_list_id": "tier-1"}

        class PriceRules:
            def find(self, query, projection):
                return AsyncRows(rules)

        with patch.object(shop_pricing, "db", SimpleNamespace(
            shop_settings=ShopSettings(), dealer_price_tiers=DealerTiers(),
            partner_profiles=PartnerProfiles(), price_rules=PriceRules(),
        )):
            result = run_immediate_coroutine(shop_pricing.resolve_price(
                {"id": "product-1", "price_minor": 10000, "currency": "EUR", "category_ids": []},
                None, 1, None, "dealer-1",
            ))

        self.assertEqual(result["unit_price_minor"], 10000)
        self.assertEqual(result["price_source"], "retail")


if __name__ == "__main__":
    unittest.main()
