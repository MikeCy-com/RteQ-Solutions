const test = require('node:test');
const assert = require('node:assert/strict');
const { isTrustedPosUrl, listSystemPrinters, resolvePrinterTest } = require('../printer-policy.cjs');

test('printer list returns only safe picker fields and sorts the default first', () => {
  const printers = listSystemPrinters([
    { name: 'Zebra_Receipt', displayName: 'Zebra Receipt', isDefault: false, options: { secret: 'omit' } },
    { name: 'Windows_Default', displayName: 'Office Printer', isDefault: true, status: 0 },
  ]);

  assert.deepEqual(printers, [
    { name: 'Windows_Default', displayName: 'Office Printer', isDefault: true },
    { name: 'Zebra_Receipt', displayName: 'Zebra Receipt', isDefault: false },
  ]);
});

test('printer list skips invalid, duplicate and oversized device names', () => {
  assert.deepEqual(listSystemPrinters([
    null,
    { name: '   ' },
    { name: 'Receipt', displayName: 'Receipt' },
    { name: 'Receipt', displayName: 'Duplicate' },
    { name: 'x'.repeat(161) },
    { displayName: 'Missing system name' },
  ]), [{ name: 'Receipt', displayName: 'Receipt', isDefault: false }]);
});

test('test-print requests must select an installed printer and a supported paper width', () => {
  const printers = [{ name: 'Receipt_58', displayName: 'Receipt printer' }];
  assert.deepEqual(resolvePrinterTest(printers, { printerName: 'Receipt_58', paperWidthMm: 58 }), {
    printerName: 'Receipt_58', paperWidthMm: 58,
  });
  assert.equal(resolvePrinterTest(printers, { printerName: 'Missing', paperWidthMm: 58 }), null);
  assert.deepEqual(resolvePrinterTest(printers, { printerName: 'Receipt_58', paperWidthMm: 80 }), {
    printerName: 'Receipt_58', paperWidthMm: 80,
  });
  assert.equal(resolvePrinterTest(printers, { printerName: 'Receipt_58', paperWidthMm: 57 }), null);
});

test('local printer access is restricted to the configured RTEQ POS route', () => {
  assert.equal(isTrustedPosUrl('https://app.rteqsolutions.com/workspace/pos', 'https://app.rteqsolutions.com'), true);
  assert.equal(isTrustedPosUrl('https://app.rteqsolutions.com/workspace/pos?terminal=1', 'https://app.rteqsolutions.com'), true);
  assert.equal(isTrustedPosUrl('https://app.rteqsolutions.com/workspace/customers', 'https://app.rteqsolutions.com'), false);
  assert.equal(isTrustedPosUrl('https://evil.test/workspace/pos', 'https://app.rteqsolutions.com'), false);
  assert.equal(isTrustedPosUrl('file:///offline.html', 'https://app.rteqsolutions.com'), false);
});
