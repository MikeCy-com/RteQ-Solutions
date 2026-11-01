import {visiblePublicNavigation,dedupeFooterColumns} from './public-navigation';

test('keeps Partner Centres and removes the ambiguous Partners menu entry',()=>{
 const items=[
  {id:'partners',path:'/partners'},
  {id:'partner_centres',path:'/partner-centres'},
  {id:'products',path:'/shop'},
 ];
 expect(visiblePublicNavigation(items).map(item=>item.id)).toEqual(['partner_centres','products']);
});

test('footer lists each destination once and drops emptied columns',()=>{
 const columns=[
  {title:'Services',links:[{path:'/support'},{path:'/services'},{path:'/support'},{path:'/training'}]},
  {title:'Network',links:[{path:'/partner-centres'},{path:'/training/'}]},
  {title:'Empty',links:[{path:'/support'}]},
 ];
 const result=dedupeFooterColumns(columns);
 expect(result.map(column=>column.links.map(link=>link.path))).toEqual([['/support','/services','/training'],['/partner-centres']]);
});
