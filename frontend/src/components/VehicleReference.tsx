import React,{useState} from 'react';
import references from '../manufacturer-references.json';
import './vehicle-reference.css';

const {logos,models}=references;
const normalize=(value:string)=>String(value||'').trim().toLowerCase();
export function referenceFor(make:string,model:string){
 return models.find(r=>normalize(r.make)===normalize(make)&&normalize(r.model)===normalize(model));
}
function ImageLink({src,label,url,logo=false}:{src:string;label:string;url:string;logo?:boolean}){
 const [failed,setFailed]=useState(false);
 if(!src||failed)return null;
 return <a href={url} target="_blank" rel="noopener noreferrer">
  <img className={logo?'vr-logo':'vr-photo'} src={src} referrerPolicy="no-referrer" alt={label}
    loading="lazy" decoding="async" onError={()=>setFailed(true)}/>
 </a>;
}
export default function VehicleReference({make,model='',el=false}:{make:string;model?:string;el?:boolean}){
 const [show,setShow]=useState(false);
 const row=referenceFor(make,model);
 const logo=logos.find(item=>normalize(item.make)===normalize(make));
 if(!row&&(!logo||model))return null;
 return <div className="vehicle-reference">
  {logo&&<ImageLink key={logo.image} src={logo.image} url={logo.source} label={logo.make} logo/>}
  {row&&<>
   {row.photo&&<ImageLink key={row.photo} src={row.photo} label={row.make+' '+row.model} url={row.source}/>}
   <div>{row.codes.length>0&&<><b>{row.codes.join(' · ')}</b><small>{row.note}</small>
    <a target="_blank" rel="noopener noreferrer" href={row.spec}>{el?'Στοιχεία κινητήρα':'Engine reference'} ↗</a></>}
    <a target="_blank" rel="noopener noreferrer" href={row.source}>{el?'Κατασκευαστής':'Manufacturer'} ↗</a>
    <button className="text-link" type="button" aria-expanded={show} onClick={()=>setShow(!show)}>{el?'Πεδίο εφαρμογής':'About these references'}</button>
    {show&&<small>{el?'Ενδεικτική εικόνα και κωδικοί για τη σειρά. Ελέγξτε την έκδοση και το έτος του οχήματος.':'Images illustrate the model family. Confirm the engine on this vehicle against its year, market and build record. This list cannot approve a service.'}</small>}
   </div>
  </>}
 </div>;
}
export function EngineDirectory({el}:{el:boolean}){
 const [q,setQ]=useState('');
 const filter=normalize(q);
 const matches=models.filter(row=>row.codes.length&&normalize([row.make,row.model,...row.codes].join(' ')).includes(filter));
 const [open,setOpen]=useState(false);
 return <details className="engine-directory" onToggle={event=>setOpen(event.currentTarget.open)}>
  <summary>{el?'Κωδικοί κινητήρων και πηγές':'Engine codes and sources'}</summary>
  {open&&<><input aria-label={el?'Κωδικός κινητήρα':'Engine code search'} type="search" placeholder="D2676, 2GD-FTV, FH16…" value={q} onChange={event=>setQ(event.target.value)}/>
   <p>{el?'Ελέγξτε το έτος και την αγορά πριν από την επιλογή.':'Reference only. Check the model year and market before recording an engine.'}</p>
   <div>{matches.map(row=><section key={row.make+row.model}><strong>{row.make} {row.model}</strong>
    <VehicleReference make={row.make} model={row.model} el={el}/></section>)}</div>
   {!matches.length&&<p>{el?'Δεν υπάρχει επιβεβαιωμένη αναφορά.':'No verified reference available.'}</p>}</>}
 </details>;
}
