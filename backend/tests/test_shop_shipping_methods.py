import pytest
from pydantic import ValidationError

from shop_management import ShippingMethod, ShippingMethodsUpdate


def method(**overrides):
    value = {
        'code': 'cy-courier',
        'name_en': 'Cyprus courier',
        'name_el': 'Ταχυμεταφορά Κύπρου',
        'carrier': 'Local carrier',
        'service_level': 'Next day',
        'countries': ['cy'],
        'tracking_url_template': 'https://carrier.example/track/{tracking_number}',
        'enabled': False,
    }
    value.update(overrides)
    return value


def test_shipping_method_normalizes_destination_codes_and_keeps_financial_data_out():
    result = ShippingMethod(**method())
    assert result.countries == ['CY']
    assert result.enabled is False
    assert 'price_minor' not in result.model_dump()
    assert 'tax_category_id' not in result.model_dump()


@pytest.mark.parametrize('template', [
    'http://carrier.example/{tracking_number}',
    'javascript:alert(1)/{tracking_number}',
    'https://carrier.example/track',
    'https://user:pass@carrier.example/{tracking_number}',
])
def test_shipping_method_rejects_unsafe_or_incomplete_tracking_templates(template):
    with pytest.raises(ValidationError):
        ShippingMethod(**method(tracking_url_template=template))


def test_shipping_method_rejects_invalid_or_duplicate_country_codes():
    with pytest.raises(ValidationError):
        ShippingMethod(**method(countries=['CYP']))
    with pytest.raises(ValidationError):
        ShippingMethod(**method(countries=['CY', 'cy']))


def test_shipping_method_update_rejects_duplicate_codes():
    first = ShippingMethod(**method())
    second = ShippingMethod(**method(name_en='Second service', code='cy-courier'))
    with pytest.raises(ValidationError):
        ShippingMethodsUpdate(revision=1, methods=[first, second], reason='Configure shipping methods')
