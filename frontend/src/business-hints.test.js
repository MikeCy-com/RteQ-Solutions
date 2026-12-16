import {businessHint} from './business-hints';

test('distinguishes Shop order creation from Sales payment-month definitions',()=>{
 expect(businessHint('gross_merchandise','en')).toContain('created in the selected period');
 expect(businessHint('sales_product_gross','en')).toContain('UTC payment month');
 expect(businessHint('sales_partner_net','en')).toContain('not a dealer payout');
 expect(businessHint('sales_average_merchandise','en')).toContain('before tax, shipping and refunds');
});
test('preserves translated contextual definitions and an explicit fallback',()=>{
 expect(businessHint('wallet_reserved','el')).not.toBe(businessHint('wallet_reserved','en'));
 expect(businessHint('status_history','el')).toContain('UTC');
 expect(businessHint('missing','en','Fallback')).toBe('Fallback');
});
