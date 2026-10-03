export const API = `${process.env.REACT_APP_BACKEND_URL}/api/v1`;
let csrf = '';
export const setCsrf = (value: string) => { csrf = value; };
export class ApiError extends Error { code: string; status: number; details:any[]; constructor(message:string, code:string, status:number,details:any[]=[]){super(message);this.code=code;this.status=status;this.details=details;} }
export async function api<T = any>(path:string, method='GET', body?:unknown, extraHeaders:Record<string,string>={}):Promise<T> {
  let response:Response;
  try { response = await fetch(`${API}${path}`, {method, credentials:'include', headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,...extraHeaders}, ...(body !== undefined ? {body:JSON.stringify(body)} : {})}); }
  catch { throw new ApiError('Connection unavailable. Please try again.','NETWORK',0); }
  const data = await response.json();
  if(!response.ok) { const e=data.error || data.detail || data; throw new ApiError(e.message || (typeof e==='string'?e:'Please check the form and try again.'), e.code || 'REQUEST_FAILED', response.status,e.details||[]); }
  return data;
}
export async function download(path:string, filename:string) {
  const r=await fetch(`${API}${path}`,{credentials:'include'});
  if(!r.ok) throw new ApiError('Download unavailable.','DOWNLOAD_FAILED',r.status);
  const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=filename;a.click();URL.revokeObjectURL(url);
}
export async function uploadFile(path:string,file:File,role?:string) {
 const form=new FormData();form.append('file',file);if(role!==undefined||path.includes('file-orders'))form.append('role',role||'input');
 const r=await fetch(`${API}${path}`,{method:'POST',credentials:'include',headers:{'X-CSRF-Token':csrf},body:form});
 const data=await r.json();if(!r.ok)throw new ApiError(data.error?.message||'Upload failed.',data.error?.code||'UPLOAD_FAILED',r.status);return data;
}