import {categoryRows,categoryDescendantIds} from './shop-category-tree';

const localized=value=>value.en;
test('nesting preserves parent/child paths and order',()=>{
 const rows=[
  {id:'child',parent_id:'root',title:{en:'Diagnostic equipment'},order:2},
  {id:'leaf',parent_id:'child',title:{en:'ADAS'},order:0},
  {id:'root',parent_id:null,title:{en:'Tools'},order:0},
  {id:'battery',parent_id:'root',title:{en:'Batteries'},order:1},
 ];
 const tree=categoryRows(rows,localized);
 expect(tree.map(x=>[x.id,x.depth])).toEqual([['root',0],['battery',1],['child',1],['leaf',2]]);
 expect(tree.find(x=>x.id==='leaf').path).toBe('Tools / Diagnostic equipment / ADAS');
 expect([...categoryDescendantIds(rows,'root')]).toEqual(expect.arrayContaining(['root','child','leaf','battery']));
});

test('orphaned historic category remains visible for staff repair',()=>{
 const rows=[{id:'orphan',parent_id:'missing',title:{en:'Historic'},order:0}];
 expect(categoryRows(rows,localized).map(x=>x.id)).toEqual(['orphan']);
});

test('drag ordering permutes only siblings while preserving revision records',()=>{
 const {reorderCategorySiblings}=require('./shop-category-tree');
 const rows=[
  {id:'root',title:{en:'Root'},parent_id:null,order:0,revision:2},
  {id:'child-a',title:{en:'Child A'},parent_id:'root',order:0,revision:3},
  {id:'child-b',title:{en:'Child B'},parent_id:'root',order:1,revision:8},
  {id:'unrelated',title:{en:'Unrelated'},parent_id:null,order:1,revision:4},
 ];
 const reordered=reorderCategorySiblings(rows,'child-a','child-b',localized);
 expect(reordered).toEqual({parent_id:'root',items:[
  {id:'child-b',revision:8},{id:'child-a',revision:3}
 ]});
 expect(reorderCategorySiblings(rows,'child-a','unrelated',localized)).toBeNull();
});

test('exiting a category landing restores all products and preserves other filters',()=>{
 const {shopCategoryFilterDestination}=require('./shop-category-tree');
 expect(shopCategoryFilterDestination('en',new URLSearchParams('brand=topdon&q=scanner&category_id=leaf')))
   .toBe('/shop?brand=topdon&q=scanner');
 expect(shopCategoryFilterDestination('el',new URLSearchParams('category_id=leaf')))
   .toBe('/el/shop');
 expect(shopCategoryFilterDestination('el',new URLSearchParams('brand=topdon'),'different'))
   .toBe('/el/shop?brand=topdon&category_id=different');
});
