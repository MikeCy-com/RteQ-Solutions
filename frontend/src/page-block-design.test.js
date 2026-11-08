import {BLOCK_DESIGN_DEFAULTS,normalizeBlockDesign,blockDesignClasses} from './page-block-design';

test('legacy blocks without design receive safe appearance presets',()=>{
 expect(normalizeBlockDesign(null)).toEqual(BLOCK_DESIGN_DEFAULTS);
 expect(blockDesignClasses(undefined)).toContain('page-design-bg-paper');
 expect(blockDesignClasses(undefined)).toContain('page-design-cols-3');
});

test('per-block size, alignment and columns feed the actual public CSS classes',()=>{
 const classes=blockDesignClasses({background:'ink',alignment:'center',columns:4,heading_size:'large',body_size:'small',padding:'compact'});
 expect(classes).toContain('page-design-bg-ink');
 expect(classes).toContain('page-design-align-center');
 expect(classes).toContain('page-design-cols-4');
 expect(classes).toContain('page-design-heading-large');
 expect(classes).toContain('page-design-body-small');
});

test('untrusted presets are ignored rather than becoming CSS class injection',()=>{
 const classes=blockDesignClasses({background:'../../bad',columns:999,heading_size:'<svg>'});
 expect(classes).not.toContain('../');
 expect(classes).not.toContain('<svg>');
 expect(classes).toContain('page-design-cols-3');
});
