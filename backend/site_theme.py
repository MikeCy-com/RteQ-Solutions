"""Validated site-wide typography tokens; no arbitrary CSS or font URLs allowed."""
from core import fail

FONT_IDS={'manrope','chakra','noto','inter','roboto'}
THEME_DEFAULTS={
    'body_font':'manrope',
    'heading_font':'chakra',
    'body_size_px':14,
    'small_size_px':12,
    'heading_scale_percent':100,
    'line_height_percent':160,
    'section_spacing_px':44,
    'card_radius_px':5,
    'content_width_px':1440,
}
THEME_RANGES={
    'body_size_px':(12,20),
    'small_size_px':(10,18),
    'heading_scale_percent':(75,150),
    'line_height_percent':(130,210),
    'section_spacing_px':(16,120),
    'card_radius_px':(0,28),
    'content_width_px':(960,1800),
}

def validate_theme(theme):
    if theme is None:return
    if not isinstance(theme,dict) or set(theme)!=set(THEME_DEFAULTS):
        fail(422,'INVALID_THEME','Website design settings must have exactly the supported typography and spacing fields.')
    for key in ('body_font','heading_font'):
        if not isinstance(theme[key],str) or theme[key] not in FONT_IDS:
            fail(422,'INVALID_FONT','Choose a supported website font.')
    for key,(low,high) in THEME_RANGES.items():
        value=theme[key]
        if type(value) is not int or not low<=value<=high:
            fail(422,'INVALID_THEME_VALUE',f'{key} must be an integer between {low} and {high}.')
