const normalizeShippingCountries = value => [...new Set(String(value || '')
  .split(',')
  .map(country => country.trim().toUpperCase())
  .filter(Boolean))];

const toShippingMethodPayload = form => ({
  id: form.id || null,
  code: String(form.code || '').trim().toLowerCase(),
  name_en: String(form.name_en || '').trim(),
  name_el: String(form.name_el || '').trim(),
  carrier: String(form.carrier || '').trim(),
  service_level: String(form.service_level || '').trim(),
  countries: normalizeShippingCountries(form.countries_text),
  tracking_url_template: String(form.tracking_url_template || '').trim(),
  enabled: Boolean(form.enabled),
  ...(form.flat_rate_text !== undefined ? { flat_rate_minor: form.flat_rate_text.trim() === '' ? null : Number(form.flat_rate_text), free_shipping_from_minor: form.free_shipping_text.trim() === '' ? null : Number(form.free_shipping_text), rate_currency: form.rate_currency || 'EUR' } : {}),
});

module.exports = { normalizeShippingCountries, toShippingMethodPayload };
