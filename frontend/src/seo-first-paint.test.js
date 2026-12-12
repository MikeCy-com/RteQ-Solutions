// Ensure the SEO server response never flashes an unstyled content dump.
const createMiddleware=require('../seo-middleware.cjs');

test.each(['/app','/app/','/login','/portal','/workspace','/events/crete/register','/el/events/crete/register?session=one','/appointments/request'])('application link %s serves the application without a false SEO 404',async path=>{
 const oldFetch=global.fetch,oldBackend=process.env.REACT_APP_BACKEND_URL;
 process.env.REACT_APP_BACKEND_URL='https://example.invalid';global.fetch=jest.fn();
 const res={set:jest.fn().mockReturnThis(),status:jest.fn().mockReturnThis(),type:jest.fn().mockReturnThis(),send:jest.fn().mockReturnThis()};
 const next=jest.fn();
 try{
  await createMiddleware(async()=>'<html><head></head><body><div id="root"></div></body></html>')({method:'GET',originalUrl:path,headers:{accept:'text/html'}},res,next);
  expect(res.send).toHaveBeenCalledWith(expect.stringContaining('id="root"'));
  expect(res.set).toHaveBeenCalledWith('X-Robots-Tag','noindex');
  expect(res.status).not.toHaveBeenCalledWith(404);expect(next).not.toHaveBeenCalled();expect(global.fetch).not.toHaveBeenCalled();
 }finally{global.fetch=oldFetch;process.env.REACT_APP_BACKEND_URL=oldBackend;}
});

test('first visit includes a styled RTEQ loading screen and the SEO fallback',async()=>{
 const oldFetch=global.fetch,oldBackend=process.env.REACT_APP_BACKEND_URL;
 const oldTimeout=AbortSignal.timeout;
 if(typeof AbortSignal.timeout!=='function')AbortSignal.timeout=()=>new AbortController().signal;
 process.env.REACT_APP_BACKEND_URL='https://example.invalid';
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({
  lang:'en',status:200,head:'<title>RTEQ</title>',body:'<main class="server-content">SEO SNAPSHOT</main>'
 })}));
 const template='<!doctype html><html lang="en"><head><title>Original</title></head><body><div id="root"></div></body></html>';
 let rendered='';
 const res={set:jest.fn().mockReturnThis(),status:jest.fn().mockReturnThis(),
  type:jest.fn().mockReturnThis(),send:jest.fn().mockImplementation(v=>{rendered=v;return res;})};
 try{
  await createMiddleware(async()=>template)({method:'GET',originalUrl:'/',headers:{accept:'text/html'}},res,()=>{throw Error('Unexpected fallback')});
  expect(rendered).toContain('id="rteq-pre-react"');
  expect(rendered).toContain('id="rteq-first-paint"');
  expect(rendered).toContain('Loading RTEQ');
  expect(rendered).toContain('class="rteq-seo-fallback"');
  expect(rendered).toContain('SEO SNAPSHOT');
  expect(rendered).not.toContain('<div id="root"><main class="server-content">');
  expect(rendered).toContain('<noscript><style>');
 }finally{global.fetch=oldFetch;process.env.REACT_APP_BACKEND_URL=oldBackend;AbortSignal.timeout=oldTimeout;}
});
