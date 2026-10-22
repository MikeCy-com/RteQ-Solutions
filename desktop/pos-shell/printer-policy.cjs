function listSystemPrinters(printers) {
  if (!Array.isArray(printers)) return [];
  const seen = new Set();
  return printers
    .filter((printer) => printer && typeof printer.name === 'string')
    .map((printer) => ({
      name: printer.name.trim(),
      displayName: typeof printer.displayName === 'string' && printer.displayName.trim()
        ? printer.displayName.trim().slice(0, 200)
        : printer.name.trim().slice(0, 200),
      isDefault: printer.isDefault === true,
    }))
    .filter((printer) => {
      const key = printer.name.toLocaleLowerCase('en-US');
      if (!printer.name || printer.name.length > 160 || seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .sort((a, b) => Number(b.isDefault) - Number(a.isDefault) || a.displayName.localeCompare(b.displayName));
}

function resolvePrinterTest(printers, request) {
  if (!request || typeof request.printerName !== 'string') return null;
  const printerName = request.printerName.trim();
  const paperWidthMm = Number(request.paperWidthMm);
  if (!printerName || printerName.length > 160 || ![58, 80].includes(paperWidthMm)) return null;
  const printer = listSystemPrinters(printers).find((item) => item.name === printerName);
  return printer ? { printerName: printer.name, paperWidthMm } : null;
}

function isTrustedPosUrl(value, trustedOrigin) {
  try {
    const current = new URL(value);
    return Boolean(trustedOrigin) && current.origin === trustedOrigin && current.pathname === '/workspace/pos';
  } catch {
    return false;
  }
}

module.exports = { isTrustedPosUrl, listSystemPrinters, resolvePrinterTest };
