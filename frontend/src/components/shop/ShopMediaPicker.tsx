import React,{useRef,useState} from 'react';
import {ImagePlus,GripVertical,Star,Trash2,Images} from 'lucide-react';
import {toast} from 'sonner';
import {api,uploadFile} from '../../api';
import {supportedImageFile} from '../../image-upload';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {Button} from '../Elements';

type Props={urls:string[];onChange:(urls:string[])=>void;max?:number;title?:string};
export default function ShopMediaPicker({urls,onChange,max=16,title}:Props){
 const {language,error}=useApp();
 const txt=(en:string,el:string)=>language==='el'?el:en;
 const [library,setLibrary]=useState<any[]>([]),[showLibrary,setShowLibrary]=useState(false);
 const [busy,setBusy]=useState(false),[progress,setProgress]=useState('');
 const dragged=useRef<number|null>(null);
 const uploadLock=useRef(false);
 const list=[...new Set((urls||[]).filter(Boolean))];
 useResourceEffect(()=>{api('/shop/media').then(setLibrary).catch(error);},[]);
 const accept=async(files:FileList|File[])=>{
  if(busy||uploadLock.current)return;
  const items=Array.from(files).slice(0,Math.max(0,max-list.length));
  if(!items.length){toast.error(txt('Image limit reached.','Εξαντλήθηκε το όριο εικόνων.'));return;}
  // A ref closes the gap before React re-renders disabled controls.
  uploadLock.current=true;
  setBusy(true);let next=list,failures=0,uploaded=0;
  let lastError:unknown=null;
  try{
   for(let i=0;i<items.length;i++){
    const file=items[i];
    if(!supportedImageFile(file)){
     failures++;continue;
    }
    setProgress(`${i+1} / ${items.length} · 0%`);
    try{
     const media=await uploadFile('/shop/media',file,undefined,{},
      {onProgress:percent=>setProgress(`${i+1} / ${items.length} · ${percent}%`)});
     if(!next.includes(media.url)){next=[...next,media.url];onChange(next);}
     setLibrary(rows=>[media,...rows.filter((row:any)=>row.id!==media.id)]);
     uploaded++;
    }catch(err){failures++;lastError=err;}
   }
   if(failures)toast.error(txt(
    `${failures} image(s) could not be uploaded. Check format, size and connection.`,
    `${failures} εικόνα/ες δεν μεταφορτώθηκαν. Ελέγξτε μορφή, μέγεθος και σύνδεση.`));
   if(uploaded)toast.success(txt(`${uploaded} image(s) uploaded.`,`${uploaded} εικόνα/ες μεταφορτώθηκαν.`));
   if(lastError&&!uploaded)error(lastError);
  }finally{uploadLock.current=false;setBusy(false);setProgress('');}
 };
 const move=(from:number,to:number)=>{if(from<0||from>=list.length||to<0||to>=list.length||from===to)return;const next=[...list],item=next.splice(from,1)[0];next.splice(to,0,item);onChange(next);};
 const addExisting=(url:string)=>{if(list.includes(url))return;if(list.length>=max){toast.error(txt('Image limit reached.','Εξαντλήθηκε το όριο εικόνων.'));return;}onChange([...list,url]);};
 return <section className="shop-media-manager" data-testid="shop-media-picker">
  <div className="shop-media-heading"><strong>{title||txt('Product images','Εικόνες προϊόντος')}</strong><span>{list.length} / {max} · {txt('First image is the main image','Η πρώτη εικόνα είναι η κύρια')}</span></div>
  <div className="shop-media-drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(e.dataTransfer.files.length)void accept(e.dataTransfer.files);}}>
   <label className="btn secondary small"><ImagePlus size={17}/>{busy?txt('Uploading','Μεταφόρτωση')+' '+progress:txt('Upload images','Μεταφόρτωση εικόνων')}<input type="file" data-testid="shop-media-upload" accept="image/png,image/jpeg,image/webp" multiple={max>1} disabled={busy||list.length>=max} onChange={e=>{if(e.target.files)void accept(e.target.files);e.target.value='';}}/></label>
   <span>{txt('Drag multiple files here or browse your computer.','Σύρετε πολλές εικόνες εδώ ή επιλέξτε από τον υπολογιστή.')}</span>
   {busy&&<output role="status" aria-live="polite" data-testid="shop-media-upload-progress">{txt('Uploading','Μεταφόρτωση')} {progress}</output>}
   <Button type="button" variant="secondary small" data-testid="shop-media-library-toggle" onClick={()=>setShowLibrary(v=>!v)}><Images size={16}/>{txt('Media library','Βιβλιοθήκη εικόνων')}</Button>
  </div>
  {showLibrary&&<div className="shop-media-library" data-testid="shop-media-library">
   {library.length?library.map(media=><button type="button" key={media.id} disabled={list.includes(media.url)||list.length>=max} onClick={()=>addExisting(media.url)} title={media.name}><img src={media.url} alt={media.name||''}/><small>{list.includes(media.url)?txt('Selected','Επιλεγμένο'):txt('Use image','Χρήση εικόνας')}</small></button>):<p>{txt('Upload a photo to add it to your Shop media library.','Μεταφορτώστε εικόνα για να εμφανιστεί στη βιβλιοθήκη.')}</p>}
  </div>}
  {list.length>0&&<div className="shop-media-grid" role="list" data-testid="shop-media-gallery">
   {list.map((url,i)=><div role="listitem" key={url} className={'shop-media-tile '+(i===0?'shop-media-cover':'')} draggable
    onDragStart={e=>{dragged.current=i;e.dataTransfer.effectAllowed='move';}}
    onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(dragged.current!==null)move(dragged.current,i);dragged.current=null;}}
    onDragEnd={()=>{dragged.current=null;}} data-testid={`shop-media-tile-${i}`}>
    <img src={url} alt={txt('Product photo','Εικόνα προϊόντος')+' '+(i+1)}/>
    <div className="shop-media-tile-actions"><span><GripVertical size={15}/>{i===0?txt('Main image','Κύρια εικόνα'):String(i+1)}</span>
    {i!==0&&<button type="button" onClick={()=>move(i,0)} title={txt('Set as main image','Ορισμός κύριας εικόνας')}><Star size={16}/></button>}
    <button type="button" data-testid={`shop-media-remove-${i}`} aria-label={txt('Remove image','Αφαίρεση εικόνας')} onClick={()=>onChange(list.filter(v=>v!==url))}><Trash2 size={16}/></button></div>
   </div>)}
  </div>}
 </section>;
}
