type Account={roles?:string[];account_type?:string;business_approval_state?:string};

export function staffAccount(user:Account){
 return Boolean(user.roles?.some(role=>!['customer','dealer'].includes(role)));
}
export function portalHome(user:Account){
 if(user.account_type==='individual')return '/portal/shop/orders';
 if(user.account_type==='business'&&user.business_approval_state!=='approved')return '/portal/business/pending';
 return '/portal';
}
export function accountHome(user?:Account|null){
 if(!user)return '/login';
 return staffAccount(user)?'/workspace':portalHome(user);
}

// Detect once per launch. In-app navigation must never replay the intro.
export const appMode=Boolean(
 window.matchMedia?.('(display-mode: standalone)').matches ||
 (navigator as Navigator & {standalone?:boolean}).standalone ||
 /^\/app\/?$/.test(window.location.pathname)
);
export const introDuration=appMode&&!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?2200:0;
export function startApp(){
 if(appMode){
  document.documentElement.dataset.rteqApp='true';
  document.title='RteQ';
  document.querySelector('meta[name=viewport]')?.setAttribute('content','width=device-width, initial-scale=1, viewport-fit=cover');
 }else{
  document.getElementById('rteq-launch')?.remove();
  captureInstall();
 }
 if(process.env.NODE_ENV==='production'&&window.isSecureContext&&'serviceWorker' in navigator){
  navigator.serviceWorker.register('/rteq-sw.js',{scope:'/',updateViaCache:'none'}).catch(()=>{
   // Browser policy can disable workers. Online sign-in must still work.
  });
 }
}

type InstallEvent=Event & {prompt:()=>Promise<unknown>};
let installPrompt:InstallEvent|null=null;
const subscribers=new Set<()=>void>();
function setPrompt(value:InstallEvent|null){
 installPrompt=value;
 subscribers.forEach(notify=>notify());
}
export function subscribeToInstall(notify:()=>void){
 subscribers.add(notify);
 return ()=>{subscribers.delete(notify);};
}
export function availableInstall(){return installPrompt;}
function captureInstall(){
 window.addEventListener('beforeinstallprompt',event=>{
  if(!('prompt' in event)||typeof event.prompt!=='function')return;
  if(/^\/(workspace|portal)(\/|$)/.test(window.location.pathname))event.preventDefault();
  setPrompt(event as InstallEvent);
 });
 window.addEventListener('appinstalled',()=>setPrompt(null));
}
export async function showInstall(){
 const prompt=installPrompt;
 if(!prompt)return;
 setPrompt(null);
 await prompt.prompt();
}
