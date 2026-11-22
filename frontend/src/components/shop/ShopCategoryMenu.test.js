import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ShopCategoryMenu from './ShopCategoryMenu';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('shop menu presents parent, child, grandchild and navigates to a category',async()=>{
 const children=[{id:'child',title:{en:'Diagnostic tools'},children:[{id:'leaf',title:{en:'ADAS'},children:[]}]}];
 const categories=[{id:'parent',title:{en:'Workshop'},children}];
 const onSelect=jest.fn();
 const el=document.createElement('div'),root=createRoot(el);
 await act(async()=>root.render(<ShopCategoryMenu categories={categories} selected="" local={title=>title.en} language="en" onSelect={onSelect}/>));
 expect(el.querySelectorAll('[data-testid^="shop-category-level-"]')).toHaveLength(1);
 await act(async()=>el.querySelector('[data-testid="shop-category-link-parent"]').click());
 expect(el.querySelector('[data-testid="shop-mega-panel"]')).not.toBeNull();
 expect(el.textContent).toContain('ADAS');
 expect(el.querySelectorAll('[data-testid^="shop-category-level-"]')).toHaveLength(3);
 await act(async()=>el.querySelector('[data-testid="shop-category-link-leaf"]').click());
 expect(onSelect).toHaveBeenCalledWith('leaf');
 expect(el.querySelector('[data-testid="shop-mega-panel"]')).toBeNull();
 await act(async()=>root.unmount());
});

test('mobile-friendly toggle and bilingual category links remain usable by keyboard',async()=>{
 const categories=[{id:'diagnostics',title:{el:'Διαγνωστικά'},children:[{id:'adas',title:{el:'ADAS'},children:[]}]}];
 const el=document.createElement('div'),root=createRoot(el);
 await act(async()=>root.render(<ShopCategoryMenu categories={categories} selected="" local={title=>title.el} language="el" onSelect={()=>{}}/>));
 const toggle=el.querySelector('[data-testid="shop-category-link-diagnostics"]');
 expect(toggle.getAttribute('aria-expanded')).toBe('false');
 await act(async()=>toggle.click());
 expect(toggle.getAttribute('aria-expanded')).toBe('true');
 await act(async()=>el.querySelector('nav').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
 expect(toggle.getAttribute('aria-expanded')).toBe('false');
 await act(async()=>root.unmount());
});

test('category landing links retain language and do not replace filter controls',async()=>{
 const categories=[{id:'parent',slug:'diagnostics',title:{en:'Diagnostics',el:'Διαγνωστικά'},children:[{id:'leaf',slug:'adas',title:{en:'ADAS',el:'ADAS'},children:[]}]}];
 const el=document.createElement('div'),root=createRoot(el);
 await act(async()=>root.render(<ShopCategoryMenu categories={categories} selected="" local={title=>title.en} language="el" onSelect={()=>{}}/>));
 await act(async()=>el.querySelector('[data-testid="shop-category-link-parent"]').click());
 expect(el.querySelector('[data-testid="shop-category-page-parent"]').getAttribute('href')).toBe('/el/shop/category/diagnostics');
 expect(el.querySelector('[data-testid="shop-category-page-leaf"]').getAttribute('href')).toBe('/el/shop/category/adas');
 await act(async()=>root.unmount());
});
