# Shop promotions and coupons

Shop managers with `shop.promotions.manage` can create and maintain coupon promotions in the Shop workspace. A promotion can apply a percentage (up to 95%) or fixed minor-unit discount to the whole cart or to one product, category, collection, or dealer. Promotions can exclude products, set minimum order amounts and total or per-customer usage limits, restrict customer types, define a date window, and control combination with existing promotional price rules.

The cart does not submit a discount amount. The API resolves current product prices, checks promotion status and dates, validates the selected target and customer scope, applies the discount in integer minor units, and returns the calculated line and cart amounts. Checkout repeats those checks and stores the discount and promotion identity on the immutable order snapshot. Coupon use is reserved transactionally and becomes redeemed only after the payment provider confirms a paid session. Provider setup failure, session expiry, or reservation expiry releases the use.

The current Shop checkout gate remains in force. This implementation does not enable checkout, approve VAT treatment, activate a payment provider, issue invoices, or authorize fulfillment. Live payment still requires the existing approved tax, lawful catalogue, and payment gates.

The unit tests cover code normalization, date normalization, target and percentage validation, minimum order, combination rules, exact minor-unit allocation, fixed discounts, and protection against a zero-value charged line. Checkout session and concurrency behavior still require the transaction-capable database and verified payment-provider test environment before those gates can be enabled.
