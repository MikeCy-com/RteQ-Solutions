import React,{useState,useRef} from 'react';
import {Plus,ChevronUp,ChevronDown,Trash2,GripVertical} from 'lucide-react';
import {moveCmsItem} from '../cms-drag';
import {normalizeBlockDesign,blockDesignClasses} from '../page-block-design';
import '../cms-visual-builder.css';
import {Button,Field} from './Elements';
import {LocaleField} from './CmsFields';
import CmsImagePicker from './CmsImagePicker';

type ContentBlock={id:string;kind:string;[key:string]:any};

const CmsEditableText=({value,onChange,as='span',label}:{value:string;onChange:(v:string)=>void;as?:'h4'|'p'|'span';label:string})=>{
 const Tag=as;
 return <Tag contentEditable suppressContentEditableWarning role="textbox" aria-label={label}
  onBlur={event=>{const next=event.currentTarget.textContent||'';if(next!==value)onChange(next);}}
 >{value}</Tag>;
};


export function ContentBlocksEditor({sections,onChange,language}:{sections:ContentBlock[];onChange:(value:ContentBlock[])=>void;language:string}){
 const[addKind,setAddKind]=useState('text');const dragIndex=useRef<number|null>(null);const childDrag=useRef<string|null>(null);const el=language==='el';const kinds=['text','image','feature_grid','call_to_action','faq'];
 const labels:Record<string,string>=el?{text:'Κείμενο',image:'Εικόνα',feature_grid:'Πλέγμα χαρακτηριστικών',call_to_action:'Κάλεσμα σε ενέργεια',faq:'Συχνές ερωτήσεις'}:{text:'Text',image:'Image',feature_grid:'Feature grid',call_to_action:'Call to action',faq:'FAQ'};
 const patch=(index:number,key:string,value:any)=>onChange(sections.map((section,i)=>i===index?{...section,[key]:value}:section));
 const add=()=>{if(sections.length>=20)return;const id='page-section-'+Date.now()+'-'+sections.length;const base:any={id,kind:addKind,title:{en:'',el:''}};if(addKind==='text')base.body={en:'',el:''};if(addKind==='image')Object.assign(base,{body:{en:'',el:''},image:'',alt:{en:'',el:''}});if(addKind==='call_to_action')Object.assign(base,{body:{en:'',el:''},button:{en:'',el:''},link:'/contact'});if(addKind==='feature_grid')base.features=[{title:{en:'',el:''},description:{en:'',el:''}}];if(addKind==='faq')base.items=[{question:{en:'',el:''},answer:{en:'',el:''}}];onChange([...sections,base]);};
 const move=(index:number,step:number)=>onChange(moveCmsItem(sections,index,index+step));
 const switchKind=(index:number,kind:string)=>{const current=sections[index];const next:any={id:current.id,kind,title:current.title||{en:'',el:''},...(current.design?{design:current.design}:{})};if(kind==='text')next.body={en:'',el:''};if(kind==='image')Object.assign(next,{body:{en:'',el:''},image:'',alt:{en:'',el:''}});if(kind==='call_to_action')Object.assign(next,{body:{en:'',el:''},button:{en:'',el:''},link:'/contact'});if(kind==='feature_grid')next.features=[{title:{en:'',el:''},description:{en:'',el:''}}];if(kind==='faq')next.items=[{question:{en:'',el:''},answer:{en:'',el:''}}];onChange(sections.map((section,i)=>i===index?next:section));};
 return <section className="page-sections-editor" data-testid="page-sections-editor">
  <header><div><h2>{el?'Τμήματα περιεχομένου':'Content blocks'}</h2><p>{el?'Συνδυάστε έως 20 ασφαλή τμήματα περιεχομένου. Συμπληρώστε τις απαιτούμενες μεταφράσεις πριν από τη δημοσίευση.':'Add up to 20 reusable content blocks. Complete the required English and Greek copy before publishing.'}</p></div><div className="page-section-add"><select data-testid="page-section-add-kind" aria-label={el?'Τύπος τμήματος':'Content block type'} value={addKind} onChange={e=>setAddKind(e.target.value)}>{kinds.map(kind=><option key={kind} value={kind}>{labels[kind]}</option>)}</select><Button type="button" variant="secondary small" data-testid="page-section-add" disabled={sections.length>=20} onClick={add}><Plus size={15}/>{el?'Προσθήκη':'Add block'}</Button></div></header>

  <div className="cms-inline-page-canvas" data-testid="cms-page-visual-builder">
   <h3>{el?'Οπτική επεξεργασία σελίδας':'Visual page builder'}</h3>
   <p>{el?'Σύρετε τις ενότητες για αλλαγή σειράς. Επεξεργαστείτε κείμενο απευθείας στην προεπισκόπηση ή χρησιμοποιήστε τις φόρμες παρακάτω.':'Drag blocks into position. Edit text directly in this preview, or use the detailed fields below.'}</p>
   {sections.map((block:any,i:number)=><section className={'cms-inline-page-box '+blockDesignClasses(block.design)} key={block.id}
    data-testid={`cms-visual-block-${block.id}`}
    onDragOver={event=>{if(dragIndex.current!==null)event.preventDefault();}}
    onDrop={event=>{if(dragIndex.current===null)return;event.preventDefault();onChange(moveCmsItem(sections,dragIndex.current,i));dragIndex.current=null;}}>
    <header><span className="cms-canvas-grab" draggable
      onDragStart={event=>{dragIndex.current=i;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',block.id);}}
      onDragEnd={()=>{dragIndex.current=null;}}><GripVertical size={16}/>{String(i+1).padStart(2,'0')} · {labels[block.kind]}</span>
     <div><button type="button" disabled={i===0} aria-label={el?'Πάνω':'Up'} onClick={()=>move(i,-1)}><ChevronUp size={14}/></button>
      <button type="button" disabled={i===sections.length-1} aria-label={el?'Κάτω':'Down'} onClick={()=>move(i,1)}><ChevronDown size={14}/></button></div>
    </header>
    <CmsEditableText key={block.id+language+'title'} as="h4" label={el?'Τίτλος ενότητας':'Block heading'}
     value={block.title?.[language]||''} onChange={v=>patch(i,'title',{...block.title,[language]:v})}/>
    {['text','image','call_to_action'].includes(block.kind)&&<CmsEditableText key={block.id+language+'body'}
     as="p" label={el?'Κείμενο ενότητας':'Block copy'}
     value={block.body?.[language]||''} onChange={v=>patch(i,'body',{...block.body,[language]:v})}/>}
    {block.kind==='image'&&block.image&&<img src={block.image} alt={block.alt?.[language]||''}/>}
    {block.kind==='feature_grid'&&(block.features||[]).length>0&&<div className="cms-canvas-tiles">
     {block.features.map((card:any,j:number)=><article className="cms-canvas-tile" key={j}
      onDragOver={event=>{event.preventDefault();event.stopPropagation();}}
      onDrop={event=>{event.preventDefault();event.stopPropagation();const active=childDrag.current;childDrag.current=null;if(active!==null&&active.startsWith(block.id+':features:'))patch(i,'features',moveCmsItem(block.features,Number(active.split(':').at(-1)),j));}}>
      <span className="cms-canvas-tile-handle" draggable
       onDragStart={event=>{event.stopPropagation();childDrag.current=block.id+':features:'+j;event.dataTransfer.setData('text/plain',String(j));}}
       onDragEnd={()=>{childDrag.current=null;}}><GripVertical size={14}/></span>
      <CmsEditableText key={block.id+':feature:'+j+language} as="h4" label={el?'Τίτλος κάρτας':'Card title'}
       value={card.title?.[language]||''} onChange={v=>patch(i,'features',block.features.map((x:any,n:number)=>n===j?{...x,title:{...x.title,[language]:v}}:x))}/>
      <CmsEditableText key={block.id+':description:'+j+language} as="p" label={el?'Περιγραφή κάρτας':'Card description'}
       value={card.description?.[language]||''} onChange={v=>patch(i,'features',block.features.map((x:any,n:number)=>n===j?{...x,description:{...x.description,[language]:v}}:x))}/>
     </article>)}</div>}
    {block.kind==='faq'&&(block.items||[]).length>0&&<div className="cms-canvas-tiles">
     {block.items.map((item:any,j:number)=><article className="cms-canvas-tile" key={j}
      onDragOver={event=>{event.preventDefault();event.stopPropagation();}}
      onDrop={event=>{event.preventDefault();event.stopPropagation();const active=childDrag.current;childDrag.current=null;if(active!==null&&active.startsWith(block.id+':faq:'))patch(i,'items',moveCmsItem(block.items,Number(active.split(':').at(-1)),j));}}>
      <span className="cms-canvas-tile-handle" draggable onDragStart={event=>{event.stopPropagation();childDrag.current=block.id+':faq:'+j;event.dataTransfer.setData('text/plain',String(j));}}
       onDragEnd={()=>{childDrag.current=null;}}><GripVertical size={14}/></span>
      <CmsEditableText key={block.id+':faq-q:'+j+language} as="h4" label={el?'Ερώτηση':'Question'}
       value={item.question?.[language]||''} onChange={v=>patch(i,'items',block.items.map((x:any,n:number)=>n===j?{...x,question:{...x.question,[language]:v}}:x))}/>
      <CmsEditableText key={block.id+':faq-a:'+j+language} as="p" label={el?'Απάντηση':'Answer'}
       value={item.answer?.[language]||''} onChange={v=>patch(i,'items',block.items.map((x:any,n:number)=>n===j?{...x,answer:{...x.answer,[language]:v}}:x))}/>
     </article>)}</div>}
    {block.kind==='call_to_action'&&<span className="cms-canvas-cta">{block.button?.[language]}</span>}
   </section>)}
   {sections.length===0&&<p className="cms-canvas-empty">{el?'Προσθέστε ενότητα παραπάνω.':'Add a block above to start.'}</p>}
  </div>
  {sections.length===0&&<div className="page-sections-empty">{el?'Προσθέστε ένα τμήμα για να ξεκινήσετε.':'Add a block to start building this content.'}</div>}
  {sections.map((section:any,index:number)=><article className="page-section-card" key={section.id} data-testid={`page-section-${section.id}`}
   onDragOver={event=>{if(dragIndex.current!==null)event.preventDefault();}}
   onDrop={event=>{if(dragIndex.current===null)return;event.preventDefault();const from=dragIndex.current;dragIndex.current=null;onChange(moveCmsItem(sections,from,index));}}>
   <div className="page-section-card-head"><strong><span className="cms-blocks-drag-handle" draggable
   onDragStart={event=>{dragIndex.current=index;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',section.id);}}
   onDragEnd={()=>{dragIndex.current=null;}}><GripVertical size={15}/></span>{String(index+1).padStart(2,'0')} · {labels[section.kind]||section.kind}</strong><div><select aria-label={el?'Τύπος τμήματος':'Content block type'} data-testid={`page-section-kind-${section.id}`} value={section.kind} onChange={e=>switchKind(index,e.target.value)}>{kinds.map(kind=><option key={kind} value={kind}>{labels[kind]}</option>)}</select><button type="button" aria-label={el?'Μετακίνηση επάνω':'Move up'} data-testid={`page-section-up-${section.id}`} disabled={index===0} onClick={()=>move(index,-1)}><ChevronUp size={15}/></button><button type="button" aria-label={el?'Μετακίνηση κάτω':'Move down'} data-testid={`page-section-down-${section.id}`} disabled={index===sections.length-1} onClick={()=>move(index,1)}><ChevronDown size={15}/></button><button type="button" aria-label={el?'Αφαίρεση':'Remove'} data-testid={`page-section-remove-${section.id}`} onClick={()=>onChange(sections.filter((_:any,i:number)=>i!==index))}><Trash2 size={15}/></button></div></div>
   <div className="cms-block-design-controls" data-testid={`page-section-design-${section.id}`}>
    <strong>{el?'Μορφοποίηση πλαισίου':'Box appearance'}</strong>
    {([
     ['background',el?'Φόντο':'Background',[['paper',el?'Ανοιχτό γκρι':'Soft gray'],['white',el?'Λευκό':'White'],['ink',el?'Σκούρο':'Dark'],['accent',el?'Χρώμα έμφασης':'Accent']]],
     ['alignment',el?'Στοίχιση':'Text alignment',[['left',el?'Αριστερά':'Left'],['center',el?'Κέντρο':'Center']]],
     ['padding',el?'Εσωτερική απόσταση':'Padding',[['compact',el?'Μικρή':'Compact'],['normal',el?'Κανονική':'Normal'],['spacious',el?'Μεγάλη':'Spacious']]],
     ['heading_size',el?'Μέγεθος τίτλου':'Heading size',[['small',el?'Μικρό':'Small'],['normal',el?'Κανονικό':'Normal'],['large',el?'Μεγάλο':'Large']]],
     ['body_size',el?'Μέγεθος κειμένου':'Body size',[['small',el?'Μικρό':'Small'],['normal',el?'Κανονικό':'Normal'],['large',el?'Μεγάλο':'Large']]],
    ] as [string,string,string[][]][]).map(([field,label,choices])=><label key={field}>{label}<select
      data-testid={`page-section-design-${field}-${section.id}`}
      value={(normalizeBlockDesign(section.design) as any)[field]}
      onChange={event=>patch(index,'design',{...normalizeBlockDesign(section.design),[field]:event.target.value})}>
      {choices.map(([key,label])=><option key={key} value={key}>{label}</option>)}
     </select></label>)}
    {section.kind==='feature_grid'&&<label>{el?'Στήλες καρτών':'Card columns'}<select
      data-testid={`page-section-design-columns-${section.id}`}
      value={normalizeBlockDesign(section.design).columns}
      onChange={event=>patch(index,'design',{...normalizeBlockDesign(section.design),columns:Number(event.target.value)})}>
      {[1,2,3,4].map(num=><option key={num} value={num}>{num}</option>)}
     </select></label>}
   </div>
   <LocaleField label={el?'Τίτλος τμήματος':'Block title'} value={section.title||{}} onChange={value=>patch(index,'title',value)} id={`page-section-title-${section.id}`}/>
   {['text','image','call_to_action'].includes(section.kind)&&<LocaleField label={section.kind==='call_to_action'?(el?'Κείμενο':'Copy'):(el?'Κείμενο τμήματος':'Block text')} value={section.body||{}} onChange={value=>patch(index,'body',value)} id={`page-section-body-${section.id}`} multiline/>}
   {section.kind==='image'&&<><Field label={el?'URL εικόνας':'Image URL'}><CmsImagePicker id={`page-section-image-${section.id}`} value={section.image||''} onChange={next=>patch(index,'image',next)}/></Field><LocaleField label={el?'Περιγραφή εικόνας':'Image alt text'} value={section.alt||{}} onChange={value=>patch(index,'alt',value)} id={`page-section-alt-${section.id}`}/></>}
   {section.kind==='call_to_action'&&<div className="page-section-cta-fields"><LocaleField label={el?'Ετικέτα κουμπιού':'Button label'} value={section.button||{}} onChange={value=>patch(index,'button',value)} id={`page-section-button-${section.id}`}/><Field label={el?'Προορισμός':'Destination'}><input data-testid={`page-section-link-${section.id}`} value={section.link||''} onChange={e=>patch(index,'link',e.target.value)} placeholder="/contact"/></Field></div>}
   {section.kind==='feature_grid'&&<div className="page-section-items"><h3>{el?'Κάρτες':'Cards'}</h3>{(section.features||[]).map((feature:any,itemIndex:number)=><div className="page-section-nested" key={itemIndex}><div><strong>{el?'Κάρτα':'Card'} {itemIndex+1}</strong><button type="button" aria-label={el?'Αφαίρεση κάρτας':'Remove card'} disabled={section.features.length<=1} onClick={()=>patch(index,'features',section.features.filter((_:any,i:number)=>i!==itemIndex))}><Trash2 size={14}/></button></div><LocaleField label={el?'Τίτλος κάρτας':'Card title'} value={feature.title||{}} onChange={value=>patch(index,'features',section.features.map((x:any,i:number)=>i===itemIndex?{...x,title:value}:x))} id={`page-section-feature-title-${section.id}-${itemIndex}`}/><LocaleField label={el?'Περιγραφή κάρτας':'Card description'} value={feature.description||{}} onChange={value=>patch(index,'features',section.features.map((x:any,i:number)=>i===itemIndex?{...x,description:value}:x))} id={`page-section-feature-description-${section.id}-${itemIndex}`} multiline/></div>)}<Button type="button" variant="secondary small" disabled={section.features.length>=8} onClick={()=>patch(index,'features',[...section.features,{title:{en:'',el:''},description:{en:'',el:''}}])}><Plus size={14}/>{el?'Προσθήκη κάρτας':'Add card'}</Button></div>}
   {section.kind==='faq'&&<div className="page-section-items"><h3>{el?'Ερωτήσεις':'Questions'}</h3>{(section.items||[]).map((item:any,itemIndex:number)=><div className="page-section-nested" key={itemIndex}><div><strong>{el?'Ερώτηση':'Question'} {itemIndex+1}</strong><button type="button" aria-label={el?'Αφαίρεση ερώτησης':'Remove question'} disabled={section.items.length<=1} onClick={()=>patch(index,'items',section.items.filter((_:any,i:number)=>i!==itemIndex))}><Trash2 size={14}/></button></div><LocaleField label={el?'Ερώτηση':'Question'} value={item.question||{}} onChange={value=>patch(index,'items',section.items.map((x:any,i:number)=>i===itemIndex?{...x,question:value}:x))} id={`page-section-faq-question-${section.id}-${itemIndex}`}/><LocaleField label={el?'Απάντηση':'Answer'} value={item.answer||{}} onChange={value=>patch(index,'items',section.items.map((x:any,i:number)=>i===itemIndex?{...x,answer:value}:x))} id={`page-section-faq-answer-${section.id}-${itemIndex}`} multiline/></div>)}<Button type="button" variant="secondary small" disabled={section.items.length>=12} onClick={()=>patch(index,'items',[...section.items,{question:{en:'',el:''},answer:{en:'',el:''}}])}><Plus size={14}/>{el?'Προσθήκη ερώτησης':'Add question'}</Button></div>}
  </article>)}
 </section>;
}

export function ContentBlocksPreview({sections,local}:{sections:ContentBlock[];local:(value:any)=>string}){return <div className="page-sections-preview" data-testid="page-sections-preview">{sections.map((section:any)=><section key={section.id}><h3>{local(section.title)}</h3>{section.kind==='image'&&section.image&&<img src={section.image} alt={local(section.alt)}/ >}{['text','image','call_to_action'].includes(section.kind)&&<p>{local(section.body)}</p>}{section.kind==='feature_grid'&&<div>{(section.features||[]).map((feature:any,i:number)=><article key={i}><strong>{local(feature.title)}</strong><p>{local(feature.description)}</p></article>)}</div>}{section.kind==='faq'&&(section.items||[]).map((item:any,i:number)=><p key={i}><strong>{local(item.question)}</strong><br/>{local(item.answer)}</p>)}{section.kind==='call_to_action'&&<button type="button" disabled>{local(section.button)}</button>}</section>)}</div>;}
