import {resolvePosScanOutcome} from './pos-scan';

test('unique variant scan adds that exact variant',()=>{
 const product={product_id:'product-1',variants:[{id:'variant-1'}]};
 expect(resolvePosScanOutcome({items:[product],scan_match:{product_id:'product-1',variant_id:'variant-1'}})).toEqual({type:'add',product,variantId:'variant-1'});
});

test('unique product scan adds the base product',()=>{
 const product={product_id:'product-1',variants:[]};
 expect(resolvePosScanOutcome({items:[product],scan_match:{product_id:'product-1',variant_id:null}})).toEqual({type:'add',product,variantId:null});
});

test('ambiguous identifiers are never automatically added',()=>{
 expect(resolvePosScanOutcome({items:[{product_id:'product-1'}],scan_ambiguous:true})).toEqual({type:'ambiguous'});
});

test('search results without an exact identifier require manual selection',()=>{
 expect(resolvePosScanOutcome({items:[{product_id:'product-1'}]})).toEqual({type:'no-exact-match'});
 expect(resolvePosScanOutcome({items:[]})).toEqual({type:'no-results'});
});
