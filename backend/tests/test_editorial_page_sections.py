"""Structured public page blocks are bounded, typed, bilingual, and safe to render."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_page_sections_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from editorial import EDITABLE, Entry, validate_page_sections


def test_page_entry_carries_typed_sections_in_publication_snapshot_fields():
    entry = Entry(title={'en': 'Services', 'el': 'Υπηρεσίες'}, slug='services', sections=[])
    assert entry.sections == []
    assert 'sections' in EDITABLE


def test_valid_feature_and_faq_sections_are_accepted_for_publication():
    validate_page_sections([
        {
            'id': 'features', 'kind': 'feature_grid',
            'title': {'en': 'Why RTEQ', 'el': 'Γιατί RTEQ'},
            'features': [{'title': {'en': 'Expertise', 'el': 'Εμπειρία'}, 'description': {'en': 'Since 2008', 'el': 'Από το 2008'}}],
        },
        {
            'id': 'faq', 'kind': 'faq',
            'title': {'en': 'Questions', 'el': 'Ερωτήσεις'},
            'items': [{'question': {'en': 'Where?', 'el': 'Πού;'}, 'answer': {'en': 'Cyprus', 'el': 'Κύπρος'}}],
        },
    ], publishing=True)


@pytest.mark.parametrize('sections', [
    [{'id': 'same', 'kind': 'text', 'title': {}, 'body': {}}, {'id': 'same', 'kind': 'text', 'title': {}, 'body': {}}],
    [{'id': 'block', 'kind': 'unknown', 'title': {}}],
    [{'id': 'feature', 'kind': 'feature_grid', 'title': {}, 'features': [], 'body': {'en': 'unexpected'}}],
    [{'id': 'action', 'kind': 'call_to_action', 'title': {}, 'body': {}, 'button': {}, 'link': 'javascript:alert(1)'}],
])
def test_invalid_or_unsafe_page_blocks_are_rejected(sections):
    with pytest.raises(HTTPException) as error:
        validate_page_sections(sections)
    assert error.value.status_code == 422


def test_published_image_and_call_to_action_require_bilingual_accessible_content():
    with pytest.raises(HTTPException) as error:
        validate_page_sections([
            {'id': 'image', 'kind': 'image', 'title': {'en': 'Gallery', 'el': 'Γκαλερί'}, 'body': {'en': 'Caption', 'el': 'Λεζάντα'}, 'image': '/gallery.webp', 'alt': {'en': 'Workshop'}}
        ], publishing=True)
    assert error.value.status_code == 422

    with pytest.raises(HTTPException) as error:
        validate_page_sections([
            {'id': 'cta', 'kind': 'call_to_action', 'title': {'en': 'Contact', 'el': 'Επικοινωνία'}, 'body': {'en': 'Ask us', 'el': 'Ρωτήστε μας'}, 'button': {'en': 'Contact us', 'el': ''}, 'link': '/contact'}
        ], publishing=True)
    assert error.value.status_code == 422
