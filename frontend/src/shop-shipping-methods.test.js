const { normalizeShippingCountries, toShippingMethodPayload } = require('./shop-shipping-methods');

test('shipping destinations are trimmed, uppercased, and deduplicated', () => {
  expect(normalizeShippingCountries(' cy, gr, CY ,, ')).toEqual(['CY', 'GR']);
});

test('shipping method payload contains operational configuration without rates or tax', () => {
  expect(toShippingMethodPayload({
    id: 'method-1',
    code: '  cy-courier ',
    name_en: ' Cyprus courier ',
    name_el: ' Ταχυμεταφορά Κύπρου ',
    carrier: ' Local carrier ',
    service_level: ' Next day ',
    countries_text: 'cy',
    tracking_url_template: 'https://carrier.example/track/{tracking_number}',
    enabled: true,
    price_minor: 500,
    tax_category_id: 'standard',
  })).toEqual({
    id: 'method-1',
    code: 'cy-courier',
    name_en: 'Cyprus courier',
    name_el: 'Ταχυμεταφορά Κύπρου',
    carrier: 'Local carrier',
    service_level: 'Next day',
    countries: ['CY'],
    tracking_url_template: 'https://carrier.example/track/{tracking_number}',
    enabled: true,
  });
});
