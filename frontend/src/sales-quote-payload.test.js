import {quoteCommercialPayload} from './sales-quote-payload';

test('quote payload keeps alternatives separate from the base quote and amounts in minor units',()=>{
 const payload=quoteCommercialPayload({
  discount_minor:'525',
  lines:[{product_id:'base-product',variant_id:'base-variant',quantity:'2',unit_price_minor:''}],
  alternatives:[{
   title:'Premium package',discount_minor:'110',
   lines:[{product_id:'alternative-product',variant_id:'',quantity:'1',unit_price_minor:'4995'}],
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


test('quote payload does not re-round existing integer minor-unit values',()=>{
 const payload=quoteCommercialPayload({
  discount_minor:'0',
  lines:[{product_id:'tool',quantity:1,unit_price_minor:'12345'}],
  alternatives:[],
 });
 expect(payload.discount_minor).toBe(0);
 expect(payload.lines[0].unit_price_minor).toBe(12345);
});
