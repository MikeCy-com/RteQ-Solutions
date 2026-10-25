import {visiblePublicNavigation} from './public-navigation';

test('keeps Partner Centres and removes the ambiguous Partners menu entry',()=>{
 const items=[
  {id:'partners',path:'/partners'},
  {id:'partner_centres',path:'/partner-centres'},
  {id:'products',path:'/shop'},
 ];
 expect(visiblePublicNavigation(items).map(item=>item.id)).toEqual(['partner_centres','products']);
});
