"""Service category CMS content is validated and published through the site workflow."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_service_category_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from editorial import validate_service_categories


def complete_category(**overrides):
    row = {
        'id': 'marine-electronics',
        'name': {'en': 'Marine electronics', 'el': 'Ηλεκτρονικά σκαφών'},
        'summary': {'en': 'Workshop support for marine systems.', 'el': 'Υποστήριξη συνεργείου για ναυτικά συστήματα.'},
        'details': [{'en': 'Diagnostics and programming.', 'el': 'Διάγνωση και προγραμματισμός.'}],
        'image': '/brand/marine.jpg', 'icon': 'ship', 'enabled': True,
    }
    row.update(overrides)
    return row


def test_legacy_categories_remain_publishable_without_new_fields():
    validate_service_categories([
        {'id': 'cars', 'name': {'en': 'Cars', 'el': 'Αυτοκίνητα'}, 'image': '/brand/cars.jpg'},
        {'id': 'marine', 'name': {'en': 'Marine', 'el': 'Σκάφη'}, 'image': '/brand/marine.jpg'},
    ], publishing=True)


def test_custom_visible_category_requires_bilingual_page_content():
    validate_service_categories([complete_category()], publishing=True)


@pytest.mark.parametrize('rows', [
    [complete_category(), complete_category()],
    [complete_category(id='remote-technician-support')],
    [complete_category(icon='unknown')],
    [complete_category(image='javascript:alert(1)')],
    [complete_category(details=[{'en': 'Only English'}])],
])
def test_invalid_service_category_content_is_rejected(rows):
    with pytest.raises(HTTPException):
        validate_service_categories(rows, publishing=True)


def test_incomplete_category_can_be_saved_as_a_hidden_draft():
    validate_service_categories([{
        'id': 'vehicle-area', 'name': {'en': '', 'el': ''},
        'summary': {'en': '', 'el': ''}, 'details': [], 'enabled': False,
    }])


def test_service_category_limit_and_identifier_are_enforced():
    with pytest.raises(HTTPException):
        validate_service_categories([complete_category(id='Marine Electronics')])
    with pytest.raises(HTTPException):
        validate_service_categories([complete_category(id=f'fleet-{index}') for index in range(51)])
