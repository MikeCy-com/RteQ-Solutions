import {changePosCartLine} from './pos-cart';

const lines=[
 {id:'line-a',product_id:'tool-1',variant_id:null,quantity:2},
 {id:'line-b',product_id:'tool-1',variant_id:'variant-2',quantity:1},
];

test('POS quantity changes preserve separate variants and return only server update fields',()=>{
 expect(changePosCartLine(lines,'line-a',1)).toEqual([
  {product_id:'tool-1',variant_id:null,quantity:3},
  {product_id:'tool-1',variant_id:'variant-2',quantity:1},
 ]);
 expect(changePosCartLine(lines,'line-a',-1)[0].quantity).toBe(1);
});

test('POS quantity controls remove a line at zero and allow an empty recoverable draft',()=>{
 expect(changePosCartLine(lines,'line-b',-1)).toEqual([
  {product_id:'tool-1',variant_id:null,quantity:2},
 ]);
 expect(changePosCartLine(lines,'line-a',-2)).toEqual([
  {product_id:'tool-1',variant_id:'variant-2',quantity:1},
 ]);
 expect(changePosCartLine([lines[0]],'line-a',-2)).toEqual([]);
 expect(changePosCartLine([{...lines[0],quantity:10000}],'line-a',1)[0].quantity).toBe(10000);
});
