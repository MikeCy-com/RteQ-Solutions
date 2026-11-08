"""Controlled website typography is stored in the audited site draft and published only after review."""
import os
import pytest
from fastapi import HTTPException
os.environ.setdefault('MONGO_URL','mongodb://localhost:27017')
os.environ.setdefault('DB_NAME','rteq_theme_tests')
os.environ.setdefault('APP_ORIGIN','https://rteq.example')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from site_theme import THEME_DEFAULTS,validate_theme
from editorial import validate_site


def site(theme):
    return {
        'brand': {'accent':'#F97316','logo':'/brand/logo.svg','hero_image':''},
        'public_nav':[],'categories':[],
        'composition':{'sections':[],'static_pages':{},'module_pages':{},'theme':theme},
    }


def test_valid_theme_passes_site_validation_and_older_site_without_theme_remains_compatible():
    validate_site(site(THEME_DEFAULTS),publishing=True)
    older=site(THEME_DEFAULTS)
    del older['composition']['theme']
    validate_site(older)


@pytest.mark.parametrize('key,value',[
    ('heading_font','url(https://bad.example)'),('body_font','serif;position:absolute'),
    ('body_size_px',999),('body_size_px',False),('small_size_px',0),
    ('heading_scale_percent',500),('content_width_px',100000),('card_radius_px',-1),
])
def test_unsafe_font_or_size_rejected(key,value):
    theme={**THEME_DEFAULTS,key:value}
    with pytest.raises(HTTPException) as exc:validate_site(site(theme))
    assert exc.value.status_code==422


def test_arbitrary_theme_fields_and_missing_fields_fail_closed():
    for value in [{**THEME_DEFAULTS,'custom_css':'body{display:none}'},
                  {k:v for k,v in THEME_DEFAULTS.items() if k!='body_font'}]:
        with pytest.raises(HTTPException):validate_theme(value)

@pytest.mark.parametrize('layout',[
    ['capabilities','capabilities'],
    ['categories'],
    ['categories','capabilities','extra'],
    ['categories',{'evil':'html'}],
])
def test_invalid_services_page_section_order_rejected(layout):
    config=site(THEME_DEFAULTS)
    config['composition']['services_layout']=layout
    with pytest.raises(HTTPException) as exc:validate_site(config)
    assert exc.value.status_code==422


def test_services_sections_allow_both_public_orderings():
    for sections in (['capabilities','categories'],['categories','capabilities']):
        config=site(THEME_DEFAULTS)
        config['composition']['services_layout']=sections
        validate_site(config,publishing=True)
