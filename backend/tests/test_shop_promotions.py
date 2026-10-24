"""Focused coverage for coupon validation and deterministic minor-unit math."""
import os
import unittest

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_promotions_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from fastapi import HTTPException

from shop_promotions import Promotion, calculate_discount


def promotion(**overrides):
    values = {
        'name': 'Autumn offer', 'code': 'autumn-15', 'discount_type': 'percentage', 'value': 1500,
        'currency': 'EUR', 'scope': 'all', 'starts_at': '2026-01-01T00:00:00Z',
        'ends_at': '2027-01-01T00:00:00Z', 'status': 'draft',
    }
    values.update(overrides)
    return Promotion(**values).model_dump()


class PromotionModelTests(unittest.TestCase):
    def test_coupon_code_is_normalized_and_dates_become_utc(self):
        row = Promotion(name='  Autumn offer  ', code=' autumn-15 ', discount_type='fixed', value=125,
            currency='EUR', starts_at='2026-01-01T03:00:00+03:00', ends_at='2027-01-01T03:00:00+03:00')
        self.assertEqual(row.code, 'AUTUMN-15')
        self.assertEqual(row.name, 'Autumn offer')
        self.assertEqual(row.starts_at, '2026-01-01T00:00:00+00:00')

    def test_scope_requires_a_target_and_percent_is_capped(self):
        with self.assertRaises(ValueError):
            promotion(scope='category')
        with self.assertRaises(ValueError):
            promotion(value=9501)

    def test_percentage_discount_is_allocated_by_eligible_line(self):
        rows, discount = calculate_discount([
            {'product_id': 'p1', 'price_minor': 1000, 'quantity': 1, 'promotion_eligible': True},
            {'product_id': 'p2', 'price_minor': 3000, 'quantity': 2, 'promotion_eligible': True},
            {'product_id': 'p3', 'price_minor': 500, 'quantity': 1, 'promotion_eligible': False},
        ], promotion())
        self.assertEqual(discount, 1050)
        self.assertEqual([row['discount_minor'] for row in rows], [150, 900, 0])
        self.assertTrue(all('promotion_eligible' not in row for row in rows))

    def test_fixed_discount_is_limited_to_eligible_value_and_distributed(self):
        rows, discount = calculate_discount([
            {'product_id': 'p1', 'price_minor': 1000, 'quantity': 1, 'promotion_eligible': True},
            {'product_id': 'p2', 'price_minor': 3000, 'quantity': 2, 'promotion_eligible': True},
        ], promotion(discount_type='fixed', value=500))
        self.assertEqual(discount, 500)
        self.assertEqual(sum(row['discount_minor'] for row in rows), 500)
        self.assertEqual([row['discount_minor'] for row in rows], [71, 429])

    def test_minimum_order_and_combinability_are_enforced(self):
        lines = [{'product_id': 'p1', 'price_minor': 1000, 'quantity': 1, 'promotion_eligible': True}]
        with self.assertRaises(HTTPException) as minimum:
            calculate_discount(lines, promotion(minimum_order_minor=2000))
        self.assertEqual(minimum.exception.detail['code'], 'PROMOTION_NOT_APPLICABLE')
        with self.assertRaises(HTTPException) as combo:
            calculate_discount([{**lines[0], 'price_source': 'promotion'}], promotion(combinable=False))
        self.assertEqual(combo.exception.detail['code'], 'PROMOTION_NOT_COMBINABLE')

    def test_discount_never_zeroes_an_eligible_line(self):
        with self.assertRaises(HTTPException) as no_discount:
            calculate_discount([{'product_id': 'p1', 'price_minor': 1, 'quantity': 1, 'promotion_eligible': True}], promotion())
        self.assertEqual(no_discount.exception.detail['code'], 'PROMOTION_NO_DISCOUNT')


if __name__ == '__main__':
    unittest.main()
