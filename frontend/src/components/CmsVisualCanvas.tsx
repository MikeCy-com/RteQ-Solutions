import React,{useRef,useState} from 'react';
import {GripVertical,Monitor,TabletSmartphone,Smartphone,Eye,ChevronUp,ChevronDown} from 'lucide-react';
import {moveCmsById,moveCmsItem} from '../cms-drag';
import {websiteThemeVariables} from '../website-theme';
import '../cms-visual-builder.css';

type Props={
 sections:any[];selectedId:string;onSelect:(id:string)=>void;
 onChange:(sections:any[])=>void;language:string;theme?:any;
};

/** Plain-text, inline-editable draft canvas. Never renders customer-supplied HTML. */
export default function CmsVisualCanvas({sections,selectedId,onSelect,onChange,language,theme}:Props){
 const [viewport,setViewport]=useState('desktop');
 const dragged=useRef<string|null>(null);
 const childDragged=useRef<string|null>(null);
 const el=language==='el',txt=(en:string,gr:string)=>el?gr:en;
 const local=(value:any)=>typeof value==='string'?value:value?.[language]||value?.en||'';
 const patch=(id:string,field:string,value:any)=>{
  onChange(sections.map(section=>section.id===id?{...section,[field]:value}:section));
 };
 const edit=(section:any,field:string,label:string,tag:'h2'|'p'|'span'='p')=>{
  const Tag=tag;
  return <Tag contentEditable suppressContentEditableWarning spellCheck
   key={section.id+field+language}
   role="textbox" aria-multiline={field==='description'}
   aria-label={label} data-testid={`cms-canvas-edit-${section.id}-${field}`}
   onClick={e=>{e.stopPropagation();onSelect(section.id);}}
   onBlur={e=>{const next=e.currentTarget.textContent||'';if(next!==local(section[field]))patch(section.id,field,{...(section[field]||{}),[language]:next});}}
  >{local(section[field])}</Tag>;
 };
 const dropSection=(to:string)=>{
  const from=dragged.current;dragged.current=null;
  if(from&&from!==to)onChange(moveCmsById(sections,from,to));
 };
 const dropChild=(section:any,key:'items'|'tabs',to:number)=>{
  const from=childDragged.current;childDragged.current=null;
  if(from===null)return;
  const parts=from.split(':');
  if(parts[0]!==section.id||parts[1]!==key)return;
  const index=Number(parts[2]);
  if(index!==to)patch(section.id,key,moveCmsItem(section[key],index,to));
 };
 const onChildDrop=(e:React.DragEvent,section:any,key:'items'|'tabs',index:number)=>{
  e.preventDefault();e.stopPropagation();dropChild(section,key,index);
 };
 return <section className="cms-canvas-studio" data-testid="cms-visual-canvas">
  <header className="cms-canvas-topbar"><div><span className="ref-eyebrow"><Eye size={15}/>{txt('VISUAL WEBSITE EDITOR','ΟΠΤΙΚΟΣ ΕΠΕΞΕΡΓΑΣΤΗΣ')}</span>
   <h2>{txt('Drag, select and edit on the page','Σύρετε, επιλέξτε και επεξεργαστείτε')}</h2>
   <p>{txt('Drag section handles or inner cards. Click headings and descriptions to type. Changes stay in the draft until reviewed and published.','Σύρετε ενότητες και κάρτες. Πατήστε σε τίτλους και περιγραφές για επεξεργασία. Οι αλλαγές παραμένουν προσχέδιο μέχρι την έγκριση.')}</p></div>
   <div className="cms-canvas-viewports" aria-label={txt('Preview width','Πλάτος προεπισκόπησης')}>
   {([['desktop',Monitor],['tablet',TabletSmartphone],['mobile',Smartphone]] as const).map(([id,Icon])=><button key={id}
    data-testid={`cms-preview-${id}`} className={viewport===id?'active':''} aria-pressed={viewport===id}
    onClick={()=>setViewport(id)} type="button" title={id}><Icon size={16}/><span>{id}</span></button>)}
   </div>
  </header>
  <div className={'cms-canvas-stage cms-canvas-'+viewport} data-testid="cms-canvas-stage">
   <div className="cms-canvas-page" style={websiteThemeVariables(theme)}>
    {sections.map((section:any,i:number)=><section key={section.id} className={'cms-canvas-section '+(selectedId===section.id?'selected':'')} data-testid={`cms-canvas-section-${section.id}`}
     onClick={()=>onSelect(section.id)}
     onDragOver={e=>{if(dragged.current)e.preventDefault();}}
     onDrop={e=>{e.preventDefault();dropSection(section.id);}}>
     <header className="cms-canvas-section-handle"><span>
      <span draggable onDragStart={e=>{dragged.current=section.id;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',section.id);}} onDragEnd={()=>{dragged.current=null;}}
       title={txt('Drag section','Σύρετε ενότητα')} className="cms-canvas-grab"><GripVertical size={17}/></span>
      {String(i+1).padStart(2,'0')} · {section.kind}
     </span><div>
      <button type="button" data-testid={`cms-canvas-up-${section.id}`} aria-label={txt('Move section up','Μετακίνηση επάνω')} disabled={i===0}
       onClick={e=>{e.stopPropagation();onChange(moveCmsItem(sections,i,i-1));}}><ChevronUp size={15}/></button>
      <button type="button" data-testid={`cms-canvas-down-${section.id}`} aria-label={txt('Move section down','Μετακίνηση κάτω')} disabled={i===sections.length-1}
       onClick={e=>{e.stopPropagation();onChange(moveCmsItem(sections,i,i+1));}}><ChevronDown size={15}/></button>
      <label className="cms-canvas-visibility"><input type="checkbox" aria-label={txt('Visible','Ορατό')} checked={section.enabled!==false}
       onChange={e=>patch(section.id,'enabled',e.target.checked)}/>{txt('Visible','Ορατό')}</label>
     </div></header>
     <div className="cms-canvas-section-content" data-disabled={section.enabled===false?'true':undefined}>
      {section.eyebrow&&<small>{local(section.eyebrow)}</small>}
      {edit(section,'title',txt('Section heading','Τίτλος ενότητας'),'h2')}
      {section.highlight&&<strong className="cms-canvas-highlight">{local(section.highlight)}</strong>}
      {edit(section,'description',txt('Section description','Περιγραφή ενότητας'),'p')}
      {section.image&&<img className="cms-canvas-cover" src={section.image} alt={local(section.alt)||local(section.title)} loading="lazy"/>}
      {section.button&&<span className="cms-canvas-cta">{local(section.button)}</span>}
      {Array.isArray(section.items)&&section.items.length>0&&<div className="cms-canvas-tiles" data-testid={`cms-canvas-tiles-${section.id}`}>
       {section.items.map((item:any,n:number)=><article key={n} className="cms-canvas-tile"
        onDragOver={e=>{e.preventDefault();e.stopPropagation();}}
        onDrop={e=>onChildDrop(e,section,'items',n)}>
        <div className="cms-canvas-tile-handle" draggable
         onDragStart={e=>{e.stopPropagation();childDragged.current=`${section.id}:items:${n}`;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(n));}}
         onDragEnd={()=>{childDragged.current=null;}}><GripVertical size={14}/>{txt('Drag card','Σύρετε κάρτα')}</div>
        <strong>{local(item.title)}</strong><p>{local(item.description)}</p></article>)}
      </div>}
      {Array.isArray(section.tabs)&&section.tabs.length>0&&<div className="cms-canvas-tiles cms-canvas-tabs">
       {section.tabs.map((item:any,n:number)=><div key={n} className="cms-canvas-tile"
        onDragOver={e=>{e.preventDefault();e.stopPropagation();}}
        onDrop={e=>onChildDrop(e,section,'tabs',n)}>
        <span className="cms-canvas-tile-handle" draggable
         onDragStart={e=>{e.stopPropagation();childDragged.current=`${section.id}:tabs:${n}`;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(n));}}
         onDragEnd={()=>{childDragged.current=null;}}><GripVertical size={13}/></span><strong>{local(item)}</strong></div>)}
      </div>}
     </div>
    </section>)}
    {sections.length===0&&<p className="cms-canvas-empty">{txt('Add a homepage section to begin.','Προσθέστε μια ενότητα για να ξεκινήσετε.')}</p>}
   </div>
  </div>
 </section>;
}
