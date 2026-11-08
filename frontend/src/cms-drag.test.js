import {moveCmsById,moveCmsItem} from './cms-drag';
test('reorder immutable homepage sections by stable id',()=>{
 const items=[{id:'hero'},{id:'cards'},{id:'footer'}];
 const moved=moveCmsById(items,'footer','hero');
 expect(moved.map(x=>x.id)).toEqual(['footer','hero','cards']);
 expect(items.map(x=>x.id)).toEqual(['hero','cards','footer']);
});
test('reorder and reject invalid drop targets without losing cards',()=>{
 const cards=['A','B','C'];
 expect(moveCmsItem(cards,0,2)).toEqual(['B','C','A']);
 expect(moveCmsItem(cards,-1,2)).toEqual(cards);
 expect(moveCmsItem(cards,2,9)).toEqual(cards);
 expect(moveCmsItem(cards,1,1)).toEqual(cards);
});
