import React from 'react';
import './HelpHint.css';

type Props={title:string;content:string};

export default function HelpHint({title,content}:Props){
 const[open,setOpen]=React.useState(false);
 const root=React.useRef<HTMLSpanElement|null>(null);
 const trigger=React.useRef<HTMLButtonElement|null>(null);
 const id=React.useId().replaceAll(':','');
 React.useEffect(()=>{
  if(!open)return;
  const onPointerDown=(event:PointerEvent)=>{
   if(root.current&&!root.current.contains(event.target as Node))setOpen(false);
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
 return <span className="rteq-help-hint" ref={root} data-testid={'help-hint-'+id}>
  <button ref={trigger} type="button" className="rteq-help-hint-trigger"
   aria-label={'More information: '+title} aria-haspopup="dialog"
   aria-expanded={open} aria-controls={open?'help-hint-panel-'+id:undefined}
   onClick={()=>setOpen(value=>!value}><span aria-hidden="true">!</span></button>
  {open&&<span className="rteq-help-hint-panel" id={'help-hint-panel-'+id}
    role="dialog" aria-label={title} data-testid="help-hint-popover">
   <span className="rteq-help-hint-panel-heading"><strong>{title}</strong>
    <button type="button" aria-label="Close information" onClick={()=>setOpen(false)}>×</button>
   </span>
   <span className="rteq-help-hint-panel-content">{content}</span>
  </span>}
 </span>;
}
