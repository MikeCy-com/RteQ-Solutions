import {quoteCommercialPayload} from './sales-quote-payload';

test('quote payload keeps alternatives separate from the base quote and amounts in minor units',()=>{
 const payload=quoteCommercialPayload({
  discount_amount:'5.25',
  lines:[{product_id:'base-product',variant_id:'base-variant',quantity:'2',unit_price:''}],
  alternatives:[{
   title:'Premium package',discount_amount:'1.10',
   lines:[{product_id:'alternative-product',variant_id:'',quantity:'1',unit_price:'49.95'}],
  }],
 });
 expect(payload).toEqual({
  discount_minor:525,
  lines:[{product_id:'base-product',variant_id:'base-variant',quantity:2,unit_price_minor:null}],
  alternatives:[{
   title:'Premium package',discount_minor:110,
   lines:[{product_id:'alternative-product',variant_id:null,quantity:1,unit_price_minor:4995}],
  }],
 });
});
