import React from 'react';
import {createPortal} from 'react-dom';
import './HelpHint.css';

type Props={title:string;content:string};

export default function HelpHint({title,content}:Props){
 const[open,setOpen]=React.useState(false);
 const[position,setPosition]=React.useState({top:16,left:16,width:320,maxHeight:360});
 const root=React.useRef<HTMLSpanElement|null>(null);
 const trigger=React.useRef<HTMLButtonElement|null>(null);
 const panel=React.useRef<HTMLDivElement|null>(null);
 const id=React.useId().replaceAll(':','');
 const updatePosition=React.useCallback(()=>{
  const rect=trigger.current?.getBoundingClientRect();
  if(!rect||typeof window==='undefined')return;
  const margin=12,gap=8;
  const width=Math.max(1,Math.min(320,window.innerWidth-2*margin));
  const left=Math.max(margin,Math.min(rect.right-width,window.innerWidth-width-margin));
  const below=Math.max(0,window.innerHeight-margin-rect.bottom-gap);
  const above=Math.max(0,rect.top-margin-gap);
  const preferredHeight=Math.min(360,panel.current?.scrollHeight||260);
  const placeAbove=below<preferredHeight&&above>below;
  const available=placeAbove?above:below;
  // At short viewport heights use the available viewport rather than clipping.
  const maxHeight=Math.max(1,Math.min(360,window.innerHeight-2*margin,available>=100?available:window.innerHeight-2*margin));
  const height=Math.min(preferredHeight,maxHeight);
  const top=Math.max(margin,Math.min(placeAbove?rect.top-gap-height:rect.bottom+gap,window.innerHeight-margin-height));
  setPosition(previous=>previous.top===top&&previous.left===left&&previous.width===width&&previous.maxHeight===maxHeight?previous:{top,left,width,maxHeight});
 },[]);
 React.useLayoutEffect(()=>{
  if(!open)return;
  updatePosition();
  panel.current?.focus({preventScroll:true});
  window.addEventListener('resize',updatePosition);
  window.addEventListener('scroll',updatePosition,true);
  return()=>{
   window.removeEventListener('resize',updatePosition);
   window.removeEventListener('scroll',updatePosition,true);
  };
 },[open,updatePosition]);
 React.useEffect(()=>{
  if(!open)return;
  const onPointerDown=(event:PointerEvent)=>{
   const target=event.target as Node;
   if(root.current?.contains(target)||panel.current?.contains(target))return;
   setOpen(false);
  };
  const onKeyDown=(event:KeyboardEvent)=>{
   if(event.key==='Escape'){
    event.preventDefault();
    event.stopPropagation();
    setOpen(false);
    trigger.current?.focus();
   }
  };
  document.addEventListener('pointerdown',onPointerDown);
  document.addEventListener('keydown',onKeyDown,true);
  return()=>{
   document.removeEventListener('pointerdown',onPointerDown);
   document.removeEventListener('keydown',onKeyDown,true);
  };
 },[open]);
 if(!content?.trim())return null;
 return <>
  <span className="rteq-help-hint" ref={root} data-testid={'help-hint-'+id}>
   <button ref={trigger} type="button" className="rteq-help-hint-trigger"
    aria-label={'More information: '+title} aria-haspopup="dialog"
    aria-expanded={open} aria-controls={open?'help-hint-panel-'+id:undefined}
    onClick={()=>setOpen(value=>!value)}><span aria-hidden="true">!</span></button>
  </span>
  {open&&typeof document!=='undefined'&&createPortal(
   <div ref={panel} className="rteq-help-hint-panel" id={'help-hint-panel-'+id}
    role="dialog" tabIndex={-1} aria-label={title} aria-describedby={'help-hint-description-'+id} data-testid="help-hint-popover"
    style={{top:position.top,left:position.left,width:position.width,maxHeight:position.maxHeight}}>
    <div className="rteq-help-hint-panel-heading"><strong>{title}</strong>
     <button type="button" aria-label="Close information" onClick={()=>{setOpen(false);trigger.current?.focus();}}>×</button>
    </div>
    <div id={'help-hint-description-'+id} className="rteq-help-hint-panel-content">{content}</div>
   </div>,document.body)}
 </>;
}
