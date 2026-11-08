import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ShopCategoryMenu from './ShopCategoryMenu';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('selected parent shows child and grandchild category levels',async()=>{
 const children=[{id:'child',title:{en:'Diagnostic tools'},children:[{id:'leaf',title:{en:'ADAS'},children:[]}]}];
 const categories=[{id:'parent',title:{en:'Workshop'},children}];
 const onSelect=jest.fn();
 const el=document.createElement('div'),root=createRoot(el);
 await act(async()=>root.render(<ShopCategoryMenu categories={categories} selected="child" local={title=>title.en} language="en" onSelect={onSelect}/>));
 expect(el.querySelectorAll('[data-testid^="shop-category-level-"]')).toHaveLength(3);
 expect(el.textContent).toContain('ADAS');
 await act(async()=>el.querySelector('[data-testid="shop-category-link-leaf"]').click());
 expect(onSelect).toHaveBeenCalledWith('leaf');
 await act(async()=>root.unmount());
});
