import {readFileSync} from 'fs';
import {join} from 'path';

const css=readFileSync(join(__dirname,'components/PublicExperience.css'),'utf8');
const layout=readFileSync(join(__dirname,'components/PublicLayoutV2.tsx'),'utf8');
const theme=readFileSync(join(__dirname,'website-theme.ts'),'utf8');

test('every public page shares the existing CMS typography theme',()=>{
 expect(layout).toContain('websiteThemeVariables');
 const design=css.slice(css.indexOf('/* Public design-system consolidation.'));
 expect(design).toContain('font-family:var(--heading)');
 expect(design).toContain('font-family:var(--font)');
 expect(design).toContain('var(--site-content-max,1440px)');
 expect(design).toContain('var(--site-section-spacing,44px)');
 expect(design).not.toMatch(/font-size\s*:/);
 expect(theme).toContain("'--heading'");
});

test('the new public design rules preserve existing responsive font size definitions',()=>{
 const design=css.slice(css.indexOf('/* Public design-system consolidation.'));
 expect(design).not.toMatch(/(?:^|[;{}\\s])font\\s*:/);
 expect(design).not.toContain('!important');
 expect(design).toContain('@media(max-width:760px)');
});

test('the public sidebar distinguishes the store from both cart destinations',()=>{
 expect(layout).toMatch(/data-testid="sidebar-shop-link"[^>]*><Store\b/);
 expect(layout).toMatch(/data-testid="public-cart-link"[^>]*><ShoppingCart\b/);
 expect(layout).toMatch(/data-testid="mobile-cart-link"[^>]*><ShoppingCart\b/);
});
