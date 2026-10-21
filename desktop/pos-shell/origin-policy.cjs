const { URL } = require('node:url');

function isRteqHost(host) {
  const normalized = host.toLowerCase();
  return normalized === 'rteqsolutions.com' || normalized.endsWith('.rteqsolutions.com');
}

function secureServerOrigin(value, allowLocalDevelopment = false) {
  let parsed;
  try { parsed = new URL(value); } catch { return null; }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) return null;
  if (parsed.protocol === 'https:' && !parsed.port && isRteqHost(parsed.hostname)) return parsed.origin;
  const localHost = ['localhost', '127.0.0.1'].includes(parsed.hostname.toLowerCase());
  if (allowLocalDevelopment && parsed.protocol === 'http:' && localHost) return parsed.origin;
  return null;
}

function verifiedUpdateUrl(value) {
  let parsed;
  try { parsed = new URL(value); } catch { return ''; }
  if (parsed.protocol !== 'https:' || parsed.port || !isRteqHost(parsed.hostname) || parsed.username || parsed.password || parsed.search || parsed.hash) return '';
  return parsed.href;
}

module.exports = { secureServerOrigin, verifiedUpdateUrl };
