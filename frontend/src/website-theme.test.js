import {WEBSITE_THEME_DEFAULTS,normalizeWebsiteTheme,websiteThemeVariables} from './website-theme';

test('existing site with no theme retains RTEQ typography defaults',()=>{
 expect(normalizeWebsiteTheme(null)).toEqual(WEBSITE_THEME_DEFAULTS);
 const css=websiteThemeVariables(undefined);
 expect(css['--fs-base']).toBe('14px');
 expect(css['--fs-5xl']).toBe('36px');
 expect(css['--font']).toContain('Manrope');
 expect(css['--heading']).toContain('Chakra Petch');
});
test('approved global fonts and pixel sizes update public style tokens',()=>{
 const css=websiteThemeVariables({...WEBSITE_THEME_DEFAULTS,body_font:'inter',heading_font:'roboto',
  body_size_px:17,small_size_px:14,heading_scale_percent:125,section_spacing_px:62});
 expect(css['--font']).toContain('Inter');
 expect(css['--heading']).toContain('Roboto');
 expect(css['--fs-base']).toBe('17px');
 expect(css['--fs-5xl']).toBe('45px');
 expect(css['--site-section-spacing']).toBe('62px');
});
test('unsafe CSS injection or out-of-range values cannot become style',()=>{
 const css=websiteThemeVariables({body_font:'var(--evil)',heading_font:'url(javascript:alert(1))',
  body_size_px:600,heading_scale_percent:999,card_radius_px:-3});
 expect(css['--font']).toContain('Manrope');
 expect(css['--heading']).toContain('Chakra Petch');
 expect(css['--fs-base']).toBe('14px');
 expect(css['--site-card-radius']).toBe('5px');
});
