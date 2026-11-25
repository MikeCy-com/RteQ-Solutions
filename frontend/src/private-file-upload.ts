/** Shared client-side hints for RTEQ's private, scan-gated upload surfaces.
 * The backend always validates the real bytes, file type and authorization.
 */
export const MAX_PRIVATE_FILE_BYTES=20*1024*1024;
export const SUPPORT_EXTENSIONS=['.pdf','.png','.jpg','.jpeg','.webp','.txt','.log','.csv'] as const;
export const CUSTOMER_DOCUMENT_EXTENSIONS=['.pdf','.png','.jpg','.jpeg','.webp','.txt','.csv'] as const;
export const TUNING_FILE_EXTENSIONS=['.bin','.ori','.mod','.pdf','.png','.jpg','.jpeg','.webp','.txt','.csv','.log'] as const;

export function privateFileIssue(file:Pick<File,'name'|'size'>,extensions:readonly string[],maxBytes=MAX_PRIVATE_FILE_BYTES):'size'|'type'|null{
 if(!file.size||file.size>maxBytes)return 'size';
 const name=(file.name||'').toLowerCase();
 return extensions.some(ext=>name.endsWith(ext))?null:'type';
}

export type BatchUploadOutcome={uploaded:number;failed:File[]};
export async function uploadPrivateBatch(
 files:readonly File[],
 send:(file:File,onProgress:(percent:number)=>void)=>Promise<unknown>,
 onProgress?:(index:number,total:number,percent:number)=>void
):Promise<BatchUploadOutcome>{
 const failed:File[]=[];
 let uploaded=0;
 for(let i=0;i<files.length;i++){
  try{
   await send(files[i],percent=>onProgress?.(i+1,files.length,percent));
   uploaded++;
  }catch{
   // A rejected file should not prevent remaining files from being uploaded.
   // Do not automatically retry: an interrupted response may already have
   // succeeded on the server and an automatic retry could duplicate an asset.
   failed.push(files[i]);
  }
 }
 return {uploaded,failed};
}
