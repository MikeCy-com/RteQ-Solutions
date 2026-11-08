import {API,api,ApiError} from './api';

const loopback=(host:string)=>['localhost','127.0.0.1','[::1]'].includes(host);

export function browserSessionTransportAvailable(pageAddress:string,apiAddress:string){
 try{
  // Production API is a same-origin relative path (/api/v1). Resolve it against
  // the page URL; never weaken the HTTPS requirement for remote hosts.
  const page=new URL(pageAddress),backend=new URL(apiAddress,page);
  if(page.protocol==='https:'&&backend.protocol==='https:')return true;
  return page.protocol==='http:'&&backend.protocol==='http:'&&loopback(page.hostname)&&loopback(backend.hostname);
 }catch{return false;}
}

export const secureBrowserSessionAvailable=()=>browserSessionTransportAvailable(window.location.href,API);

export async function confirmBrowserSession(expectedUserId:string){
 const session=await api('/auth/session');
 if(!session.user||session.user.id!==expectedUserId||typeof session.csrf!=='string'||!session.csrf){
  throw new ApiError('Your browser could not keep the sign-in session. Open the HTTPS site address and allow its required cookies, then sign in again.','SESSION_NOT_PERSISTED',401);
 }
 return session;
}
