import {shopOrderAddressLines,shopOrderLineTotalMinor} from './shop-order-details';

test('uses a saved line total or derives a bounded display fallback',()=>{
 expect(shopOrderLineTotalMinor({line_total_minor:350,price_minor:100,quantity:4})).toBe(350);
 expect(shopOrderLineTotalMinor({price_minor:100,quantity:4,discount_minor:50})).toBe(350);
 expect(shopOrderLineTotalMinor({price_minor:Number.MAX_SAFE_INTEGER,quantity:2})).toBeNull();
});

test('does not derive a line total from invalid values',()=>{
 expect(shopOrderLineTotalMinor({price_minor:100,quantity:-1})).toBeNull();
 expect(shopOrderLineTotalMinor({price_minor:'100',quantity:1})).toBeNull();
});

test('formats only customer address fields and handles missing addresses',()=>{
 expect(shopOrderAddressLines({name:' Alex Driver ',line1:' 1 Road ',line2:'',postal_code:'1000',city:'Nicosia',country:'CY',internal_note:'private'})).toEqual(['Alex Driver','1 Road','1000 Nicosia','CY']);
 expect(shopOrderAddressLines(null)).toEqual([]);
 expect(shopOrderAddressLines(['not','an','address'])).toEqual([]);
});
