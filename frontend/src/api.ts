export const API = `${process.env.REACT_APP_BACKEND_URL}/api/v1`;
let csrf = '';
export const setCsrf = (value: string) => { csrf = value; };
export class ApiError extends Error { code: string; status: number; details:any[]; constructor(message:string, code:string, status:number,details:any[]=[]){super(message);this.code=code;this.status=status;this.details=details;} }
async function readJson(response:Response,path:string):Promise<any> {
  try { return await response.json(); }
  catch { throw new ApiError(`The server returned an invalid response for ${path} (HTTP ${response.status}). Please refresh and try again.`,'INVALID_RESPONSE',response.status); }
}
export async function api<T = any>(path:string, method='GET', body?:unknown, extraHeaders:Record<string,string>={}):Promise<T> {
  let response:Response;
  try { response = await fetch(`${API}${path}`, {method, credentials:'include', headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,...extraHeaders}, ...(body !== undefined ? {body:JSON.stringify(body)} : {})}); }
  catch { throw new ApiError('Connection unavailable. Please try again.','NETWORK',0); }
  const data = await readJson(response,path);
  if(!response.ok) { const e=data.error || data.detail || data; throw new ApiError(e.message || (typeof e==='string'?e:'Please check the form and try again.'), e.code || 'REQUEST_FAILED', response.status,e.details||[]); }
  return data;
}
export async function publicApi<T = any>(path:string, method='GET', body?:unknown):Promise<T> {
  let response:Response;
  try { response = await fetch(`${API}${path}`, {method, credentials:'omit', referrerPolicy:'no-referrer', headers:{'Content-Type':'application/json'}, ...(body !== undefined ? {body:JSON.stringify(body)} : {})}); }
  catch { throw new ApiError('Connection unavailable. Please try again.','NETWORK',0); }
  const data = await readJson(response,path);
  if(!response.ok) { const e=data.error || data.detail || data; throw new ApiError(e.message || (typeof e==='string'?e:'Please check the form and try again.'), e.code || 'REQUEST_FAILED', response.status,e.details||[]); }
  return data;
}
export async function download(path:string, filename:string) {
  const r=await fetch(`${API}${path}`,{credentials:'include'});
  if(!r.ok) throw new ApiError('Download unavailable.','DOWNLOAD_FAILED',r.status);
  const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=filename;a.click();URL.revokeObjectURL(url);
}
export async function uploadFile(path:string,file:File,role?:string,metadata:Record<string,string>={}) {
 const form=new FormData();form.append('file',file);if(role!==undefined||path.includes('file-orders'))form.append('role',role||'input');
 Object.entries(metadata).forEach(([key,value])=>form.append(key,value));
 const r=await fetch(`${API}${path}`,{method:'POST',credentials:'include',headers:{'X-CSRF-Token':csrf},body:form});
 const data=await readJson(r,path);if(!r.ok)throw new ApiError(data.error?.message||'Upload failed.',data.error?.code||'UPLOAD_FAILED',r.status);return data;
}
export async function streamApi(path:string,body:unknown,onEvent:(type:string,data:any)=>void,signal?:AbortSignal){
 const r=await fetch(API+path,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(body),signal});
 if(!r.ok){const d=await readJson(r,path);throw new ApiError(d.error?.message||'AI request unavailable.',d.error?.code||'AI_REQUEST_FAILED',r.status);}
 if(!r.body)throw new ApiError('AI stream unavailable.','AI_REQUEST_FAILED',502);
 const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';
 try{while(true){const{value,done}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let end;
  while((end=buffer.indexOf('\n\n'))>=0){const block=buffer.slice(0,end);buffer=buffer.slice(end+2);let type='message',data='';for(const line of block.split('\n')){if(line.startsWith('event:'))type=line.slice(6).trim();if(line.startsWith('data:'))data+=line.slice(5).trim();}if(data)onEvent(type,JSON.parse(data));}
 }}finally{reader.releaseLock();}
}
