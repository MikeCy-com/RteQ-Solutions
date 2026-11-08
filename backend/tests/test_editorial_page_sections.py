"""Structured public page blocks are bounded, typed, bilingual, and safe to render."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_page_sections_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from editorial import EDITABLE, Entry, validate_entry, validate_page_sections, validate_site
from shop_catalog import Product, localized_validate


def text_block():
    return [{'id': 'details', 'kind': 'text', 'title': {'en': 'Details', 'el': 'Λεπτομέρειες'},
             'body': {'en': 'More information', 'el': 'Περισσότερες πληροφορίες'}}]


def test_page_entry_carries_typed_sections_in_publication_snapshot_fields():
    entry = Entry(title={'en': 'Services', 'el': 'Υπηρεσίες'}, slug='services', sections=[])
    assert entry.sections == []
    assert 'sections' in EDITABLE


@pytest.mark.parametrize('kind', ['pages', 'training', 'events', 'categories', 'blog_posts', 'blog_categories', 'articles'])
def test_any_editorial_cms_entry_can_carry_safe_content_blocks(kind):
    validate_entry({
        'kind': kind, 'title': {'en': 'Title', 'el': 'Τίτλος'}, 'slug': 'content-record',
        'description': {'en': 'Summary', 'el': 'Περίληψη'}, 'body': {'en': 'Body', 'el': 'Κείμενο'},
        'sections': text_block(), 'image': '', 'alt': {}, 'seo_title': {}, 'seo_description': {},
        'source_url': '', 'registration_url': '', 'venue': {}, 'event_organizer': {},
    })


def test_shop_product_cms_accepts_and_validates_public_content_blocks():
    product = Product(title={'en': 'Tool', 'el': 'Εργαλείο'}, slug='tool', sku='TOOL-01',
                      description={'en': 'Summary', 'el': 'Περίληψη'}, body={'en': 'Overview', 'el': 'Επισκόπηση'},
                      sections=text_block())
    localized_validate(product.model_dump(), publish=True)
    assert product.sections == text_block()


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


def test_standalone_module_pages_accept_bilingual_landing_content_without_becoming_static_pages():
    validate_site({
        'brand': {'accent': '#F97316', 'logo': '/brand/logo.png', 'hero_image': '/brand/hero.jpg'},
        'public_nav': [], 'categories': [],
        'composition': {
            'sections': [], 'static_pages': {},
            'module_pages': {
                'events': {
                    'title': {'en': 'Events', 'el': 'Εκδηλώσεις'},
                    'description': {'en': 'Meet the RTEQ team.', 'el': 'Γνωρίστε την ομάδα RTEQ.'},
                    'sections': text_block() + [
                        {'id': 'registration', 'kind': 'call_to_action',
                         'title': {'en': 'Register', 'el': 'Εγγραφή'},
                         'body': {'en': 'Open event registration.', 'el': 'Ανοίξτε την εγγραφή εκδήλωσης.'},
                         'button': {'en': 'Register', 'el': 'Εγγραφή'},
                         'link': 'https://events.example/register'},
                    ],
                },
                'training': {'title': {'en': '', 'el': ''}, 'description': {'en': '', 'el': ''}, 'sections': []},
                'partner_centres': {'title': {'en': '', 'el': ''}, 'description': {'en': '', 'el': ''}, 'sections': []},
            },
        },
    })


@pytest.mark.parametrize('module_pages', [
    {'press': {'title': {}, 'description': {}, 'sections': []}},
    {'events': {'title': {}, 'description': {}, 'sections': [], 'contact_methods': []}},
    {'training': {'title': {}, 'description': {}, 'sections': [{'id': 'bad', 'kind': 'call_to_action', 'title': {}, 'body': {}, 'button': {}, 'link': 'javascript:alert(1)'}]}},
])
def test_standalone_module_page_settings_reject_unsupported_shape_or_unsafe_links(module_pages):
    with pytest.raises(HTTPException) as error:
        validate_site({
            'brand': {'accent': '#F97316', 'logo': '/brand/logo.png', 'hero_image': '/brand/hero.jpg'},
            'public_nav': [], 'categories': [],
            'composition': {'sections': [], 'static_pages': {}, 'module_pages': module_pages},
        })
    assert error.value.status_code == 422



def test_visual_block_presets_are_safe_and_support_four_card_columns():
    sections=[{'id':'features','kind':'feature_grid','title':{'en':'Features','el':'Χαρακτηριστικά'},
        'features':[{'title':{'en':'Tool','el':'Εργαλείο'},'description':{'en':'Diagnostics','el':'Διάγνωση'}}],
        'design':{'background':'ink','alignment':'center','padding':'spacious',
                  'heading_size':'large','body_size':'normal','columns':4}}]
    validate_page_sections(sections,publishing=True)


@pytest.mark.parametrize('design',[
    {'background':'url(javascript:alert(1))'},
    {'columns':0},
    {'columns':True},
    {'columns':50},
    {'extra_html':'<img src=x>'},
    ['paper'],
])
def test_visual_block_design_rejects_injection_or_unbounded_dimensions(design):
    with pytest.raises(HTTPException) as error:
        validate_page_sections([{'id':'copy','kind':'text',
            'title':{'en':'Example','el':'Παράδειγμα'},
            'body':{'en':'Content','el':'Περιεχόμενο'},'design':design}])
    assert error.value.status_code==422
