import React,{useLayoutEffect,useRef,useState} from 'react';
import {ImagePlus,Images,Link2,X} from 'lucide-react';
import {toast} from 'sonner';
import {api,uploadFile} from '../api';
import {supportedImageFile} from '../image-upload';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import '../cms-managed-images.css';

type MediaAsset={id:string;url:string;name:string;archived?:boolean};
type Props={value:string;onChange:(value:string)=>void;id?:string;label?:string};

/** Shared CMS image field: upload into the existing managed media store,
 * select an already-uploaded asset, or retain a legacy HTTPS/site-relative URL.
 * Content only stores the managed /api/v1/media/{id} reference, never raw bytes.
 */
export default function CmsImagePicker({value,onChange,id,label}:Props){
 const {language,error}=useApp();
 const el=language==='el';
 const [busy,setBusy]=useState(false);
 const [progress,setProgress]=useState(0);
 const uploadLock=useRef(false);
 const [showLibrary,setShowLibrary]=useState(false);
 const [library,setLibrary]=useState<MediaAsset[]>([]);
 const [loading,setLoading]=useState(false);
 const currentChange=useRef(onChange);
 const mounted=useRef(false);
 useLayoutEffect(()=>{currentChange.current=onChange;});
 useLayoutEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 useResourceEffect(()=>{
  if(!showLibrary)return;
  let active=true;
  setLoading(true);
  api('/cms/media').then((rows:MediaAsset[])=>{if(active)setLibrary(rows.filter(r=>!r.archived));})
   .catch((e:unknown)=>{if(active)error(e);})
   .finally(()=>{if(active)setLoading(false);});
  return ()=>{active=false;};
 },[showLibrary]);
 const upload=async(file?:File)=>{
  if(!file||uploadLock.current)return;
  if(!supportedImageFile(file)){
   toast.error(el?'Επιλέξτε εικόνα JPEG, PNG ή WebP έως 10 MB.':'Choose a JPEG, PNG or WebP image up to 10 MB.');
   return;
  }
  uploadLock.current=true;
  setBusy(true);
  setProgress(0);
  try{
   const asset:MediaAsset=await uploadFile('/cms/media',file,undefined,{},
    {onProgress:percent=>{if(mounted.current)setProgress(percent);}});
   if(!mounted.current)return;
   currentChange.current(asset.url);
   setLibrary(rows=>[asset,...rows.filter(r=>r.id!==asset.id)]);
   toast.success(el?'Η εικόνα αποθηκεύτηκε στη βιβλιοθήκη.':'Image saved to the media library.');
  }catch(e){if(mounted.current)error(e);}finally{uploadLock.current=false;if(mounted.current){setBusy(false);setProgress(0);}}
 };
 return <div className="cms-managed-image-picker" data-testid={id?undefined:'cms-image-picker'}>
  {label&&<span className="cms-managed-image-label">{label}</span>}
  <div className="cms-managed-image-actions">
   <label className="btn secondary small">
    <ImagePlus size={15}/>{busy?`${el?'Μεταφόρτωση':'Uploading'} ${progress}%`:(el?'Μεταφόρτωση εικόνας':'Upload image')}
    <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} data-testid={id? id+'-upload':undefined}
     style={{display:'none'}} onChange={e=>{void upload(e.target.files?.[0]);e.target.value='';}}/>
   </label>
   <button type="button" className="btn secondary small" onClick={()=>setShowLibrary(v=>!v)} disabled={busy} data-testid={id?id+'-library':undefined}>
    <Images size={15}/>{el?'Βιβλιοθήκη':'Media library'}
   </button>
  </div>
  {showLibrary&&<div className="cms-managed-image-library" data-testid={id?id+'-library-grid':undefined}>
   {loading?<p>{el?'Φόρτωση…':'Loading…'}</p>:library.length?
    <div className="cms-managed-image-library-grid">{library.map(asset=><button type="button" key={asset.id}
     title={asset.name} aria-label={asset.name} disabled={busy} onClick={()=>{onChange(asset.url);setShowLibrary(false);}}>
     <img src={asset.url} alt={asset.name} loading="lazy"/><span>{asset.name}</span></button>)}</div>
    :<p>{el?'Δεν υπάρχουν ακόμη εικόνες.':'No uploaded images yet.'}</p>}
  </div>}
  {busy&&<output role="status" aria-live="polite" data-testid={id?id+'-progress':'cms-image-upload-progress'}>{progress}%</output>}
  <div className="cms-managed-image-link"><Link2 size={15}/>
   <input id={id} data-testid={id} aria-label={el?'Σύνδεσμος εικόνας':'Image URL'}
    value={value||''} disabled={busy} onChange={e=>onChange(e.target.value)}
    placeholder={el?'URL εικόνας ή αποθηκευμένη διαδρομή':'Image URL or saved media path'}/>
   {!!value&&<button type="button" title={el?'Αφαίρεση επιλογής':'Clear image'} aria-label={el?'Αφαίρεση επιλογής':'Clear image'}
    disabled={busy} onClick={()=>onChange('')}><X size={15}/></button>}
  </div>
  {!!value&&<img className="cms-managed-image-preview" src={value} alt={el?'Προεπισκόπηση επιλεγμένης εικόνας':'Selected image preview'}/>}
 </div>;
}
