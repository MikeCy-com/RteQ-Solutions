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
