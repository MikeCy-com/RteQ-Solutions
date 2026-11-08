import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ShopCategoryMenu from './ShopCategoryMenu';

jest.mock('../../public-links',()=>({
 PublicLink:({to,children,...props})=>require('react').createElement('a',{...props,href:to},children),
}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

const sample=[
 {id:'diagnostics',slug:'diagnostics',title:{en:'Diagnostics',el:'Διαγνωστικά'},children:[
  {id:'integrated',slug:'integrated-tools',title:{en:'Integrated tools',el:'Ενσωματωμένα εργαλεία'},children:[
   {id:'adas',slug:'adas',title:{en:'ADAS',el:'ADAS'},children:[]}
  ]},
  {id:'midlevel',slug:'mid-level',title:{en:'Mid-level tools',el:'Εργαλεία μεσαίας κατηγορίας'},children:[]}
 ]},
 {id:'power',slug:'power-solutions',title:{en:'Power solutions',el:'Λύσεις ισχύος'},children:[]}
];
async function mount({language='en',selected=''}={}){
 const element=document.createElement('div'),root=createRoot(element),onSelect=jest.fn();
 await act(async()=>root.render(<ShopCategoryMenu categories={sample} selected={selected}
  local={item=>item?.[language]||item?.en||''} language={language} onSelect={onSelect}/>));
 return {element,root,onSelect};
}
test('mega-menu opens and exposes real nested landing links',async()=>{
 const {element,root}=await mount();
 expect(element.querySelector('[data-testid="shop-mega-panel"]')).toBeNull();
 await act(async()=>element.querySelector('[data-testid="shop-category-link-diagnostics"]').click());
 expect(element.querySelector('[data-testid="shop-mega-panel"]')).not.toBeNull();
 expect(element.querySelector('[data-testid="shop-category-page-adas"]').getAttribute('href')).toBe('/shop/category/adas');
 expect(element.querySelector('[data-testid="shop-category-page-diagnostics"]').getAttribute('href')).toBe('/shop/category/diagnostics');
 await act(async()=>root.unmount());
});
test('Greek navigation and keyboard close are functional',async()=>{
 const {element,root}=await mount({language:'el',selected:'integrated'});
 expect(element.textContent).toContain('Διαγνωστικά');
 expect(element.querySelector('[data-testid="shop-mega-panel"]')).not.toBeNull();
 await act(async()=>element.querySelector('nav').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
 expect(element.querySelector('[data-testid="shop-mega-panel"]')).toBeNull();
 await act(async()=>root.unmount());
});
test('filtering products still works without navigating away',async()=>{
 const {element,root,onSelect}=await mount();
 await act(async()=>element.querySelector('[data-testid="shop-category-link-power"]').click());
 const panel=element.querySelector('[data-testid="shop-mega-panel"]');
 await act(async()=>panel.querySelector('button').click()); // close via header button
 await act(async()=>element.querySelector('[data-testid="shop-category-link-power"]').click());
 const filter=Array.from(element.querySelectorAll('.shop-mega-actions button'))[0];
 await act(async()=>filter.click());
 expect(onSelect).toHaveBeenCalledWith('power');
 await act(async()=>element.querySelector('[data-testid="shop-category-all"]').click());
 expect(onSelect).toHaveBeenCalledWith('');
 await act(async()=>root.unmount());
});
