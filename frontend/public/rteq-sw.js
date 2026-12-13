// Only backend GET navigations can be retried. Never store session data,
// submit a form again, or replace a sign-in or permission response.
function retryPage(offline) {
 const en=offline?'Check your connection.':'RteQ is temporarily unavailable. Please try again.';
 const el=offline?'Ελέγξτε τη σύνδεσή σας.':'Το RteQ δεν είναι προσωρινά διαθέσιμο. Δοκιμάστε ξανά.';
 return new Response(
  '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+
  '<title>RteQ</title><style>body{display:grid;place-items:center;min-height:100vh;margin:0;background:#101114;color:white;font:16px system-ui;text-align:center}main{padding:24px}a{display:inline-block;padding:14px 26px;background:#ffa51b;color:#101114;border-radius:12px;font-weight:bold;text-decoration:none}</style>'+
  '<main><h1>RteQ</h1><p>'+en+'</p><p lang="el">'+el+'</p><a href="/app">Retry · Επανάληψη</a></main></html>',
  {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
   'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"}});
}

function interrupted(response) {
 if(response.redirected)return false;
 // During a proxy switch the default route briefly returns a plain-text 404.
 // Preserve application-level 404 pages and all authentication responses.
 return [502,503,504].includes(response.status) ||
  (response.status===404 && /^text\/plain\b/i.test(response.headers.get('Content-Type')||''));
}

async function navigate(request) {
 try {
  const first=await fetch(request);
  if(!interrupted(first))return first;
  if(first.headers.has('Retry-After'))return retryPage(false);
  await new Promise(resolve=>setTimeout(resolve,1500));
  const second=await fetch(request);
  return interrupted(second)?retryPage(false):second;
 } catch {
  return retryPage(true);
 }
}

self.addEventListener('fetch',event=>{
 const request=event.request;
 if(request.method!=='GET'||request.mode!=='navigate')return;
 const url=new URL(request.url);
 if(url.origin!==self.location.origin||!/^\/(app|login|workspace|portal)(\/|$)/.test(url.pathname))return;
 event.respondWith(navigate(request));
});
