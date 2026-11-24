/** Browser MIME information is sometimes absent (e.g. files supplied by
 * drag-and-drop or older devices). The backend always verifies the bytes.
 */
export const supportedImageFile=(file:{name:string;type:string;size:number},maxBytes=10*1024*1024)=>{
 if(!file.size||file.size>maxBytes)return false;
 const mime=(file.type||'').toLowerCase();
 if(['image/jpeg','image/png','image/webp'].includes(mime))return true;
 // Only fall back to the extension when the browser did not supply a MIME type.
 return !mime&&/\.(jpe?g|png|webp)$/i.test(file.name||'');
};
