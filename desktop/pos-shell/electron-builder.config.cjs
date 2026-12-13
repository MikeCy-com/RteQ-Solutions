const updateUrl = process.env.RTEQ_POS_UPDATE_URL;
const certificateSubjectName = process.env.WINDOWS_CERT_SUBJECT;

if (updateUrl) {
  let parsed;
  try { parsed = new URL(updateUrl); } catch { throw new Error('RTEQ_POS_UPDATE_URL must be a valid HTTPS URL.'); }
  const host = parsed.hostname.toLowerCase();
  if (parsed.protocol !== 'https:' || parsed.port || (host !== 'rteqsolutions.com' && !host.endsWith('.rteqsolutions.com'))) {
    throw new Error('RTEQ_POS_UPDATE_URL must use the approved HTTPS RTEQ domain on port 443.');
  }
}

module.exports = {
  appId: 'com.rteqsolutions.pos',
  productName: 'RTEQ POS',
  directories: { output: 'dist' },
  files: ['main.cjs', 'preload.cjs', 'origin-policy.cjs', 'printer-policy.cjs', 'receipt-print.cjs', 'offline.html', 'offline.js', 'package.json'],
  asar: true,
  // Production builds remain signed by default; only the isolated CI candidate may opt out.
  forceCodeSigning: process.env.RTEQ_POS_ALLOW_UNSIGNED_CI !== 'true',
  win: {
    icon: 'build/rteq-pos.ico',
    target: [{ target: 'nsis', arch: ['x64'] }],
    ...(certificateSubjectName ? { signtoolOptions: { certificateSubjectName } } : {}),
    signAndEditExecutable: true,
  },
  nsis: {
    oneClick: false,
    perMachine: false,
    allowToChangeInstallationDirectory: true,
    createDesktopShortcut: true,
    createStartMenuShortcut: true,
    shortcutName: 'RTEQ POS',
    deleteAppDataOnUninstall: false,
  },
  ...(updateUrl ? { publish: [{ provider: 'generic', url: updateUrl }] } : {}),
};
