const PUBLIC_PREFIXES=['/products','/shop','/services','/support','/training','/knowledge','/partners','/company','/our-evolution','/rebrand','/contact','/search','/cart','/pages','/brands','/el','/en'];
const {randomBytes}=require('crypto');
function secureHTML(html,res){
 const nonce=randomBytes(24).toString('base64');
 const dev=process.env.NODE_ENV!=='production'?" 'unsafe-eval'":'';
 const policy=`default-src 'self'; script-src 'self' 'nonce-${nonce}'${dev}; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob: https:; connect-src 'self' ${process.env.REACT_APP_BACKEND_URL} wss:; object-src 'none'; frame-src https://www.google.com https://maps.google.com; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; worker-src 'self' blob:`;
 // The nonce is in the HTTP header so the trusted edge can also nonce its security challenge.
 res.set('Content-Security-Policy',policy).set('Cache-Control','no-cache, no-transform').set('X-Content-Type-Options','nosniff').set('Referrer-Policy','no-referrer');
 return html.replace(/<meta\s+http-equiv="Content-Security-Policy"[^>]*>/i,'')
  .replace(/<script\b(?![^>]*\bnonce=)/g,`<script nonce="${nonce}"`)
  .replace('</head>',`<meta name="csp-nonce" content="${nonce}"></head>`);
}
/** Shared by the development server and the production Node static host. No crawler-only branch. */
module.exports=function createSeoMiddleware(readTemplate){
 return async function seoMiddleware(req,res,next){
  const url=new URL(req.originalUrl||req.url,'http://internal');const path=url.pathname;
  if(req.method!=='GET'||path.startsWith('/api/')||path.startsWith('/static/')||path.startsWith('/brand/'))return next();
  // Prevent CDN analytics injection into consent-sensitive pages; do not loosen script-src.
  res.set('Cache-Control','no-cache, no-transform');
  const backend=process.env.REACT_APP_BACKEND_URL;
  if(!backend)return next(new Error('REACT_APP_BACKEND_URL is required'));
  if(path==='/robots.txt'||path==='/sitemap.xml'){
   try{const r=await fetch(backend+'/api/v1/seo/'+path.slice(1),{signal:AbortSignal.timeout(6000)});res.status(r.status).type(path.endsWith('xml')?'application/xml':'text/plain').send(await r.text());}catch{res.status(503).type('text/plain').send('SEO service temporarily unavailable');}return;
  }
  if(path.startsWith('/__emergent_overlay__'))return next();
  const bookingForm=/^\/(?:(?:el|en)\/)?(?:events\/[^/]+\/register|appointments\/request)\/?$/.test(path);
  if(bookingForm||/^\/(app|workspace|portal|login|register|setup|payment|customer-invitation|verify-email|password-reset|quote-response)(\/|$)/.test(path)){
   if(req.headers.accept&&!req.headers.accept.includes('text/html')&&!req.headers.accept.includes('*/*'))return next();
   try{return res.set('X-Robots-Tag','noindex').type('html').send(secureHTML(await readTemplate(),res));}catch{return next();}
  }
  if(/\.[a-z0-9]{2,8}$/i.test(path))return next();
  if(req.headers.accept&&!req.headers.accept.includes('text/html')&&!req.headers.accept.includes('*/*'))return next();
  try{
   const r=await fetch(backend+'/api/v1/seo/resolve?path='+encodeURIComponent(path),{signal:AbortSignal.timeout(6000)});
   if(!r.ok)throw new Error('SEO service unavailable');const meta=await r.json();
   if(meta.location)return res.redirect(meta.status,meta.location);
   let html=await readTemplate();
   html=html.replace(/<title>[\s\S]*?<\/title>/i,'').replace(/<meta\s+name=["']description["'][^>]*>/i,'');
   // The SEO fallback is useful to crawlers, but must never flash as a raw
   // unstyled website while the browser downloads and starts the React bundle.
   // Render the same page to every user: a styled boot screen until React mounts,
   // with the readable HTML fallback still present for no-JavaScript visitors.
   const bootStyles=`<style id="rteq-first-paint">
    #rteq-pre-react{position:fixed;inset:0;z-index:9999;display:grid;place-items:center;background:#0c1116;color:#f6f8f7;font:600 14px/1.7 system-ui,sans-serif;text-align:center}
    #rteq-pre-react .rteq-first-paint-card{display:grid;justify-items:center;gap:15px;padding:32px;max-width:90vw}
    #rteq-pre-react img{display:block;width:160px;max-width:55vw;height:65px;object-fit:contain}
    #rteq-pre-react .rteq-first-paint-bar{height:3px;width:150px;max-width:50vw;overflow:hidden;border-radius:20px;background:#303d45}
    #rteq-pre-react .rteq-first-paint-bar::after{content:"";display:block;width:35%;height:100%;background:#ffa51b;box-shadow:0 0 14px #ffa51b;animation:rteq-boot-slide 1.5s ease-in-out infinite}
    #rteq-pre-react .rteq-seo-fallback{position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important}
    @keyframes rteq-boot-slide{0%{transform:translateX(-110%)}100%{transform:translateX(430%)}}
    @media(prefers-reduced-motion:reduce){#rteq-pre-react .rteq-first-paint-bar::after{animation:none;width:100%}}
   </style>`;
   const bootLabel=meta.lang==='el'?'Φόρτωση RTEQ…':'Loading RTEQ…';
   const boot=`<div id="rteq-pre-react"><div class="rteq-first-paint-card" role="status" aria-label="${bootLabel}">
     <img src="/brand/rteq-logo.svg" alt="RTEQ Solutions" width="160" height="65">
     <div class="rteq-first-paint-bar" aria-hidden="true"></div><span>${bootLabel}</span>
    </div><div class="rteq-seo-fallback">${meta.body}</div></div>`;
   const noJs=`<noscript><style>#rteq-pre-react{position:static;display:block;background:#fff;color:#14202a;text-align:left}
    #rteq-pre-react .rteq-first-paint-card{display:none}
    #rteq-pre-react .rteq-seo-fallback{position:static!important;width:auto!important;height:auto!important;clip:auto!important;white-space:normal!important;overflow:visible!important;padding:25px}
   </style></noscript>`;
   html=html.replace('</head>',meta.head+bootStyles+noJs+'</head>')
    .replace(/<html\s+lang="[^"]*"/,`<html lang="${meta.lang}"`)
    .replace('<div id="root"></div>','<div id="root">'+boot+'</div>');
   res.status(meta.status).set('X-Frame-Options','DENY').type('html').send(secureHTML(html,res));
  }catch(e){
   // Serve the application with an explicit noindex fallback, never pretend unknown content is indexable.
   res.set('X-Robots-Tag','noindex');next();
  }
 };
};
