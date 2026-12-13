// Exercise the real compiled frontend, without contacting any production service.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {once} = require('node:events');
const {test} = require('node:test');
const {checkBuild, start} = require('../frontend/website-server.cjs');
const build = path.resolve(__dirname, '../frontend/build');

test('partial releases are rejected before listening', async t => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'rteq-check-'));
  t.after(() => fs.rm(temp, {recursive:true, force:true}));
  const assets = {entrypoints:['main.js','main.css'], files:{chunk:'/lazy.js'}};
  const manifest = {name:'RteQ', start_url:'/app', display:'standalone', icons:[{src:'/icon.png'}]};
  const files = {'asset-manifest.json':JSON.stringify(assets), 'manifest.json':JSON.stringify(manifest),
    'index.html':'<link href="/main.css"><script src="/main.js"></script>',
    'main.js':'a', 'main.css':'b', 'brand/rteq-180.png':'i', 'icon.png':'j', 'rteq-sw.js':'w'};
  await fs.mkdir(path.join(temp,'brand'));
  for(const [name,value] of Object.entries(files)) await fs.writeFile(path.join(temp,name),value);
  await assert.rejects(checkBuild(temp),/lazy\.js/);
  await fs.writeFile(path.join(temp,'lazy.js'),'chunk');
  await checkBuild(temp);
  await fs.truncate(path.join(temp,'rteq-sw.js'));
  await assert.rejects(checkBuild(temp),/Empty build asset/);
});

test('readiness, installed routes and asset policy on the production server', async t => {
  process.env.PORT = '0';
  process.env.REACT_APP_BACKEND_URL = 'http://127.0.0.1:1';
  process.env.NODE_ENV = 'production';
  const server = await start(build,'127.0.0.1');
  t.after(() => server.close());
  if (!server.listening) await once(server,'listening');
  const get = route => fetch('http://127.0.0.1:'+server.address().port+route);
  const ready = await get('/readyz');
  assert.equal(ready.status,204);
  assert.equal(ready.headers.get('cache-control'),'no-store');
  for(const route of ['/app','/login','/portal','/workspace']){
    const res = await get(route);
    assert.equal(res.status,200);
    assert.equal(res.headers.get('x-robots-tag'),'noindex');
    assert.match(res.headers.get('content-security-policy'),/frame-ancestors 'none'/);
    assert.match(await res.text(),/rteq-launch/);
  }
  for(const route of ['/manifest.json','/rteq-sw.js','/brand/rteq-180.png']){
    const res = await get(route);
    assert.equal(res.status,200);
    assert.match(res.headers.get('cache-control'),/no-cache/);
    assert.deepEqual(Buffer.from(await res.arrayBuffer()),await fs.readFile(path.join(build,route)));
  }
  const assets = JSON.parse(await fs.readFile(path.join(build,'asset-manifest.json'),'utf8'));
  for (const asset of assets.entrypoints) {
    const res = await get('/'+asset.replace(/^\/+/,''));
    assert.equal(res.status,200);
    assert.match(res.headers.get('cache-control'),/immutable/);
    assert.deepEqual(Buffer.from(await res.arrayBuffer()),await fs.readFile(path.join(build,asset)));
  }
  const missing = await get('/static/js/gone.12345678.js');
  assert.equal(missing.status,404);
  assert.equal(missing.headers.get('cache-control'),'no-store');
});
