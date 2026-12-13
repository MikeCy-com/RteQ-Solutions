// The proxy serves /api for BOTH apex and www. Same-origin requests avoid
// cross-origin cookie/CORS failures and keep session-bound CSRF checks intact.
const devBackendOrigin = process.env.NODE_ENV === 'development'
  ? (process.env.REACT_APP_BACKEND_URL || '').replace(/\/$/,'')
  : '';
export const API = devBackendOrigin ? `${devBackendOrigin}/api/v1` : '/api/v1';
let csrf = '';
export const setCsrf = (value: string) => { csrf = value; };
const sessionInvalidationHandlers=new Set<()=>void>();
export const onSessionInvalidated=(handler:()=>void)=>{sessionInvalidationHandlers.add(handler);return()=>{sessionInvalidationHandlers.delete(handler);};};
function invalidateSession(){csrf='';sessionInvalidationHandlers.forEach(handler=>handler());}
export class ApiError extends Error { code: string; status: number; details:any[]; constructor(message:string, code:string, status:number,details:any[]=[]){super(message);this.code=code;this.status=status;this.details=details;} }
function responseError(data:any,status:number){
 const e=data.error||data.detail||data;
 const error=new ApiError(e.message||(typeof e==='string'?e:'Please check the form and try again.'),e.code||'REQUEST_FAILED',status,e.details||[]);
 if(status===401&&['AUTH_REQUIRED','SESSION_EXPIRED','SESSION_REVOKED'].includes(error.code))invalidateSession();
 return error;
}
async function readJson(response:Response,path:string):Promise<any> {
  try { return await response.json(); }
  catch { throw new ApiError(`The server returned an invalid response for ${path} (HTTP ${response.status}). Please refresh and try again.`,'INVALID_RESPONSE',response.status); }
}
let signalRequestId=0;
async function signalFetch(path:string,perform:()=>Promise<Response>):Promise<Response>{
 const observable=path.startsWith('/public/')&&typeof document!=='undefined'&&typeof CustomEvent!=='undefined';
 if(!observable)return perform();
 const id=++signalRequestId;
 const emit=(state:'start'|'end')=>document.dispatchEvent(new CustomEvent('rteq:network-activity',{detail:{id,state}}));
 emit('start');
 try{return await perform();}
 finally{emit('end');}
}
export async function api<T = any>(path:string, method='GET', body?:unknown, extraHeaders:Record<string,string>={},signal?:AbortSignal):Promise<T> {
  let response:Response;
  try { response = await signalFetch(path,()=>fetch(`${API}${path}`, {method, signal, credentials:'include', headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,...extraHeaders}, ...(body !== undefined ? {body:JSON.stringify(body)} : {})})); }
  catch { throw new ApiError('Connection unavailable. Please try again.','NETWORK',0); }
  const data = await readJson(response,path);
  if(!response.ok)throw responseError(data,response.status);
  return data;
}
export async function publicApi<T = any>(path:string, method='GET', body?:unknown):Promise<T> {
  let response:Response;
  try { response = await signalFetch(path,()=>fetch(`${API}${path}`, {method, credentials:'omit', referrerPolicy:'no-referrer', headers:{'Content-Type':'application/json'}, ...(body !== undefined ? {body:JSON.stringify(body)} : {})})); }
  catch { throw new ApiError('Connection unavailable. Please try again.','NETWORK',0); }
  const data = await readJson(response,path);
  if(!response.ok) { const e=data.error || data.detail || data; throw new ApiError(e.message || (typeof e==='string'?e:'Please check the form and try again.'), e.code || 'REQUEST_FAILED', response.status,e.details||[]); }
  return data;
}
export async function download(path:string, filename:string) {
  const r=await fetch(`${API}${path}`,{credentials:'include'});
  if(!r.ok){if(r.status===401)invalidateSession();throw new ApiError('Download unavailable.','DOWNLOAD_FAILED',r.status);}
  const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=filename;a.click();URL.revokeObjectURL(url);
}
export type UploadOptions={onProgress?:(percent:number)=>void;signal?:AbortSignal};
export async function uploadFile(path:string,file:File,role?:string,metadata:Record<string,string>={},options:UploadOptions={}) {
 const form=new FormData();form.append('file',file);if(role!==undefined||path.includes('file-orders'))form.append('role',role||'input');
 Object.entries(metadata).forEach(([key,value])=>form.append(key,value));
 if(options.onProgress&&typeof XMLHttpRequest!=='undefined'){
  // fetch does not expose upload progress. Use XHR only when progress was
  // requested, keeping the existing fetch path intact for other consumers.
  return await new Promise<any>((resolve,reject)=>{
   if(options.signal?.aborted){reject(new ApiError('Upload cancelled.','UPLOAD_CANCELLED',0));return;}
   const xhr=new XMLHttpRequest();
   const cancelled=()=>xhr.abort();
   const clean=()=>options.signal?.removeEventListener('abort',cancelled);
   xhr.open('POST',`${API}${path}`,true);
   xhr.withCredentials=true;
   xhr.setRequestHeader('X-CSRF-Token',csrf);
   xhr.upload.onprogress=event=>{
    if(event.lengthComputable&&event.total>0){
     // 100% must mean that the API accepted and saved the file, not merely
     // that the browser finished sending bytes.
     options.onProgress?.(Math.min(99,Math.round(event.loaded/event.total*100)));
    }
   };
   xhr.onerror=()=>{clean();reject(new ApiError('Upload could not reach the server. Check your connection and retry.','UPLOAD_NETWORK',0));};
   xhr.onabort=()=>{clean();reject(new ApiError('Upload cancelled.','UPLOAD_CANCELLED',0));};
   xhr.onload=()=>{
    clean();
    if(xhr.status===413){
     reject(new ApiError('File exceeds the server upload limit. Choose a smaller file.','UPLOAD_TOO_LARGE',413));
     return;
    }
    let data:any;
    try{data=JSON.parse(xhr.responseText);}
    catch{
     reject(new ApiError(`The server returned an invalid response for ${path} (HTTP ${xhr.status}). Please refresh and try again.`,'INVALID_RESPONSE',xhr.status));
     return;
    }
    if(xhr.status<200||xhr.status>=300){reject(responseError(data,xhr.status));return;}
    options.onProgress?.(100);
    resolve(data);
   };
   options.signal?.addEventListener('abort',cancelled,{once:true});
   xhr.send(form);
  });
 }
 let r:Response;
 try{r=await fetch(`${API}${path}`,{method:'POST',credentials:'include',headers:{'X-CSRF-Token':csrf},body:form,signal:options.signal});}
 catch(e){
  if(options.signal?.aborted)throw new ApiError('Upload cancelled.','UPLOAD_CANCELLED',0);
  throw new ApiError('Upload could not reach the server. Check your connection and retry.','UPLOAD_NETWORK',0);
 }
 if(r.status===413)throw new ApiError('File exceeds the server upload limit. Choose a smaller file.','UPLOAD_TOO_LARGE',413);
 const data=await readJson(r,path);
 if(!r.ok)throw responseError(data,r.status);
 options.onProgress?.(100);
 return data;
}
/** Progress-aware file upload. Uses the existing cookie and CSRF policy.
 * Browser fetch does not consistently expose request upload progress. */
export function uploadFileWithProgress(
 path:string,file:File,role:'input'|'output'|undefined,metadata:Record<string,string>,
 onProgress:(percent:number)=>void,signal?:AbortSignal,
):Promise<any>{
 return new Promise((resolve,reject)=>{
  const form=new FormData();
  form.append('file',file);
  if(role!==undefined||path.includes('file-orders'))form.append('role',role||'input');
  Object.entries(metadata).forEach(([key,value])=>{if(value)form.append(key,value);});
  const xhr=new XMLHttpRequest();
  let settled=false;
  const finish=(error?:Error,data?:any)=>{
   if(settled)return;
   settled=true;signal?.removeEventListener('abort',abort);
   if(error)reject(error);else resolve(data);
  };
  const abort=()=>xhr.abort();
  if(signal?.aborted){reject(new ApiError('Upload cancelled.','ABORTED',0));return;}
  signal?.addEventListener('abort',abort,{once:true});
  xhr.open('POST',`${API}${path}`,true);
  xhr.withCredentials=true;
  xhr.timeout=120000;
  xhr.setRequestHeader('X-CSRF-Token',csrf);
  xhr.upload.onprogress=event=>{
   if(event.lengthComputable&&event.total>0)
    onProgress(Math.max(0,Math.min(99,Math.round(100*event.loaded/event.total))));
  };
  xhr.onload=()=>{
   let body:any;
   try{body=JSON.parse(xhr.responseText);}
   catch {finish(new ApiError('The server returned an invalid upload response.','INVALID_RESPONSE',xhr.status));return;}
   if(xhr.status<200||xhr.status>=300){
    finish(responseError(body,xhr.status));return;
   }
   onProgress(100);finish(undefined,body);
  };
  xhr.onerror=()=>finish(new ApiError('Connection interrupted. Reconnect and retry the upload.','NETWORK',0));
  xhr.ontimeout=()=>finish(new ApiError('Upload timed out. Check your connection and retry.','NETWORK',0));
  xhr.onabort=()=>finish(new ApiError('Upload cancelled.','ABORTED',0));
  xhr.send(form);
 });
}

export async function streamApi(path:string,body:unknown,onEvent:(type:string,data:any)=>void,signal?:AbortSignal){
 const r=await fetch(API+path,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(body),signal});
 if(!r.ok)throw responseError(await readJson(r,path),r.status);
 if(!r.body)throw new ApiError('AI stream unavailable.','AI_REQUEST_FAILED',502);
 const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';
 try{while(true){const{value,done}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let end;
  while((end=buffer.indexOf('\n\n'))>=0){const block=buffer.slice(0,end);buffer=buffer.slice(end+2);let type='message',data='';for(const line of block.split('\n')){if(line.startsWith('event:'))type=line.slice(6).trim();if(line.startsWith('data:'))data+=line.slice(5).trim();}if(data)onEvent(type,JSON.parse(data));}
 }}finally{reader.releaseLock();}
}
