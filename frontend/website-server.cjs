'use strict';
require('dotenv').config();
const express = require('express');
const path = require('node:path');
const fs = require('node:fs/promises');
const createSeoMiddleware = require('./seo-middleware.cjs');

// The proxy should only send traffic to a complete build. Checking the public
// homepage here would make local readiness depend on the proxy and SEO API.
async function checkBuild(dir) {
  const read = file => fs.readFile(path.join(dir, file), 'utf8');
  const [html, assets, manifest] = await Promise.all([
    read('index.html'), read('asset-manifest.json').then(JSON.parse),
    read('manifest.json').then(JSON.parse),
  ]);
  if (manifest.start_url !== '/app' || manifest.display !== 'standalone' ||
      manifest.name !== 'RteQ' || !Array.isArray(manifest.icons) || !manifest.icons.length) {
    throw new Error('Invalid RteQ launcher manifest');
  }
  for (const ext of ['.js', '.css']) {
    if (!assets.entrypoints.some(file => file.endsWith(ext))) throw new Error('Missing entry ' + ext);
  }
  for (const file of assets.entrypoints) {
    if (!html.includes(file)) throw new Error('Entry missing from index.html');
  }
  const required = new Set([
    ...assets.entrypoints, 'rteq-sw.js', 'brand/rteq-180.png',
    ...manifest.icons.map(icon => icon.src),
    ...Object.values(assets.files).filter(file => /\.(js|css)$/.test(file)),
  ]);
  await Promise.all([...required].map(async file => {
    const target = path.resolve(dir, file.replace(/^\/+/, ''));
    if (!target.startsWith(dir + path.sep)) throw new Error('Invalid build path');
    const info = await fs.stat(target);
    if (!info.isFile() || !info.size) throw new Error('Empty build asset ' + file);
  }));
}

async function start(dir = path.join(__dirname, 'build'), host = '0.0.0.0') {
  if (!process.env.PORT || !process.env.REACT_APP_BACKEND_URL) {
    throw new Error('PORT and REACT_APP_BACKEND_URL are required');
  }
  await checkBuild(dir);
  const app = express();
  const index = path.join(dir, 'index.html');
  app.disable('x-powered-by');
  app.get('/readyz', (_req, res) => res.set('Cache-Control', 'no-store').status(204).end());
  app.use(createSeoMiddleware(() => fs.readFile(index, 'utf8')));
  app.use(express.static(dir, {
    index: false,
    setHeaders(res, file) {
      // Only fingerprinted files survive a release without revalidation.
      const relative = path.relative(dir, file).split(path.sep).join('/');
      const hashed = /^static\/.*\.[a-f0-9]{8,}\./i.test(relative);
      res.setHeader('Cache-Control', hashed ? 'public, max-age=31536000, immutable' : 'no-cache, no-transform');
      res.setHeader('X-Content-Type-Options', 'nosniff');
      if (relative === 'manifest.json') res.setHeader('Content-Type', 'application/manifest+json');
    },
  }));
  // Never send a successful HTML response for a stale chunk or missing worker.
  app.get(['/static/*', '/brand/*', '/manifest.json', '/rteq-sw.js', '/asset-manifest.json'],
    (_req, res) => res.set('Cache-Control', 'no-store').status(404).end());
  app.get('*', (_req, res) => res.set('X-Robots-Tag', 'noindex').sendFile(index));
  return app.listen(Number(process.env.PORT), host);
}

if (require.main === module) {
  start().then(server => {
    // Node running as PID 1 must handle SIGTERM explicitly. Drain requests
    // within the normal Docker grace period instead of waiting for SIGKILL.
    const drain = () => {
      server.close();
      setTimeout(() => server.closeAllConnections(), 8000).unref();
    };
    process.once('SIGTERM', drain);
    process.once('SIGINT', drain);
  }).catch(error => {
    console.error('Website startup failed', error.message);
    process.exitCode = 1;
  });
}
module.exports = {checkBuild, start};
