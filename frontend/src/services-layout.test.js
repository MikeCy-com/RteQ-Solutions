import fs from 'fs';
import path from 'path';

/** Layout regressions: prevent visually inverted breadcrumb text and wrong card ordering. */
const component=fs.readFileSync(path.join(__dirname,'pages/PublicExpansion.tsx'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'public-expansion.css'),'utf8');
test('specialist RTEQ services appear before vehicle type cards',()=>{
 const specialist=component.indexOf('<section className="service-capabilities">');
 const vehicle=component.indexOf('<section className="service-category-section">');
 expect(specialist).toBeGreaterThan(0);
 expect(vehicle).toBeGreaterThan(specialist);
});
test('service and event breadcrumbs never invert their text',()=>{
 const rule=css.match(/\.expansion-breadcrumb\{([^}]+)\}/)?.[1]||'';
 expect(rule).not.toMatch(/transform:\s*rotate\s*\(\s*180deg\s*\)/);
 expect(css).not.toMatch(/\.expansion-breadcrumb svg\s*\{[^}]*transform:\s*rotate/);
 const links=component.match(/className="expansion-breadcrumb"[^>]*><ArrowLeft\b/g)||[];
 expect(links).toHaveLength(2);
});
test('five vehicle categories fit one desktop row, with responsive columns',()=>{
 expect(css).toContain('.service-category-section .service-category-grid{grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}');
 expect(css).toContain('@media(max-width:1099px){.service-category-section .service-category-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}');
 expect(css).toContain('@media(max-width:760px){.service-category-section .service-category-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}');
 expect(css).toContain('@media(max-width:460px){.service-category-section .service-category-grid{grid-template-columns:minmax(0,1fr)}}');
});
