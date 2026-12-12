// Only handle failed backend page navigations. Always get current HTML from
// the server. No snapshots of sessions, orders, messages, API data or assets.
self.addEventListener('fetch',event=>{
 const request=event.request;
 if(request.method!=='GET'||request.mode!=='navigate')return;
 const url=new URL(request.url);
 if(url.origin!==self.location.origin||!/^\/(app|login|workspace|portal)(\/|$)/.test(url.pathname))return;
 event.respondWith(fetch(request).catch(()=>new Response(
  '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+
  '<title>RteQ</title><style>body{display:grid;place-items:center;min-height:100vh;margin:0;background:#101114;color:white;font:16px system-ui;text-align:center}a{display:inline-block;padding:14px 26px;background:#ffa51b;color:#101114;border-radius:12px;font-weight:bold;text-decoration:none}</style>'+
  '<main><h1>RteQ</h1><p>Check your connection.</p><p lang="el">Ελέγξτε τη σύνδεσή σας.</p><a href="/app">Retry · Επανάληψη</a></main></html>',
  {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
   'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"}})));
});
