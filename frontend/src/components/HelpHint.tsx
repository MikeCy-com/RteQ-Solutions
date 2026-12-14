import React from 'react';
import {createPortal} from 'react-dom';
import './HelpHint.css';

type Props={title:string;content:string};

export default function HelpHint({title,content}:Props){
 const[open,setOpen]=React.useState(false);
 const[position,setPosition]=React.useState({top:0,left:16,width:320,above:false});
 const root=React.useRef<HTMLSpanElement|null>(null);
 const trigger=React.useRef<HTMLButtonElement|null>(null);
 const panel=React.useRef<HTMLDivElement|null>(null);
 const id=React.useId().replaceAll(':','');
 const updatePosition=React.useCallback(()=>{
  const rect=trigger.current?.getBoundingClientRect();
  if(!rect||typeof window==='undefined')return;
  const width=Math.min(320,Math.max(220,window.innerWidth-32));
  const left=Math.max(16,Math.min(rect.right-width,window.innerWidth-width-16));
  const estimatedHeight=Math.min(260,window.innerHeight-32);
  const above=rect.bottom+8+estimatedHeight>window.innerHeight-16&&rect.top>estimatedHeight+16;
  setPosition({top:above?rect.top-8:rect.bottom+8,left,width,above});
 },[]);
 React.useLayoutEffect(()=>{
  if(!open)return;
  updatePosition();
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
    setOpen(false);
    trigger.current?.focus();
   }
  };
  document.addEventListener('pointerdown',onPointerDown);
  document.addEventListener('keydown',onKeyDown);
  return()=>{
   document.removeEventListener('pointerdown',onPointerDown);
   document.removeEventListener('keydown',onKeyDown);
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
    role="dialog" aria-label={title} data-testid="help-hint-popover"
    style={{top:position.top,left:position.left,width:position.width,transform:position.above?'translateY(-100%)':undefined}}>
    <div className="rteq-help-hint-panel-heading"><strong>{title}</strong>
     <button type="button" aria-label="Close information" onClick={()=>setOpen(false)}>×</button>
    </div>
    <div className="rteq-help-hint-panel-content">{content}</div>
   </div>,document.body)}
 </>;
}
