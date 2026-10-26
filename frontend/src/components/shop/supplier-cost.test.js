import {parseQuotedCost,quotedCostInput,quotedCostLabel} from './supplier-cost';

test.each([['125.50','EUR',12550],['0.01','EUR',1],['125','JPY',125],['12.345','KWD',12345],['','EUR',null]])('keeps a quoted %s %s amount exact', (value,currency,expected)=>{
 expect(parseQuotedCost(value,currency)).toBe(expected);
 if(expected!==null)expect(parseQuotedCost(quotedCostInput(expected,currency),currency)).toBe(expected);
});
test.each([['1.001','EUR'],['1.1','JPY'],['1e3','EUR'],['-1','EUR'],['1,50','EUR'],['1000000000','EUR']])('rejects unrepresentable quoted cost %s %s', (value,currency)=>{
 expect(()=>parseQuotedCost(value,currency)).toThrow();
});
test('cost formatting preserves the currency and handles unset quotes',()=>{
 expect(quotedCostLabel(12550,'EUR','en')).toContain('125.50');
 expect(quotedCostLabel(null,'EUR','en')).toBe('—');
});
