import React,{useRef} from 'react';
import {moveCmsItem} from '../cms-drag';
import {Plus,Trash2,ChevronUp,ChevronDown,ImagePlus,GripVertical} from 'lucide-react';
import {Field,Button} from './Elements';
import {useApp} from '../context';
import CmsImagePicker from './CmsImagePicker';

export const LocaleField=({label,value,onChange,id,multiline=false,disabled=false}:{label:string;value:any;onChange:(v:any)=>void;id:string;multiline?:boolean;disabled?:boolean})=>{
 return <div className="cms-localized-fields">{['en','el'].map(lang=><Field key={lang} label={`${label} · ${lang.toUpperCase()}`}>{multiline?<textarea data-testid={`${id}-${lang}`} rows={3} disabled={disabled} value={value?.[lang]||''} onChange={e=>onChange({...value,[lang]:e.target.value})}/>:<input data-testid={`${id}-${lang}`} disabled={disabled} value={value?.[lang]||''} onChange={e=>onChange({...value,[lang]:e.target.value})}/>}</Field>)}</div>;
};

/** Schema-shaped editor: users edit all existing bilingual fields, links and list items without writing JSON. */
export const StructuredFields=({value,onChange,path='field',label=''}:{value:any;onChange:(v:any)=>void;path?:string;label?:string})=>{
 const{t}=useApp();const dragged=useRef<number|null>(null);const caption=label||path.split('.').pop()||'';const id='cms-field-'+path.replaceAll('.','-');
 if(value===null||value===undefined)return null;
 if(typeof value==='boolean')return <label className="checkbox-label"><input type="checkbox" data-testid={id} checked={value} onChange={e=>onChange(e.target.checked)}/>{t(caption)}</label>;
 if(typeof value==='number')return <Field label={t(caption)}><input type="number" data-testid={id} value={value} onChange={e=>onChange(Number(e.target.value))}/></Field>;
 if(typeof value==='string'&&/^(image|hero_image|logo|thumbnail|banner|background_image|cover_image|icon_image)$/i.test(caption))return <CmsImagePicker label={t(caption)} id={id} value={value} onChange={onChange}/>;
 if(typeof value==='string')return <Field label={t(caption)}>{value.length>100||/description|body|text|subtitle/i.test(caption)?<textarea data-testid={id} rows={3} value={value} onChange={e=>onChange(e.target.value)}/>:<input data-testid={id} value={value} onChange={e=>onChange(e.target.value)}/>}</Field>;
 if(!Array.isArray(value)&&Object.keys(value).every(k=>['en','el'].includes(k)))return <LocaleField label={t(caption)} id={id} value={value} onChange={onChange} multiline={/description|body|text|subtitle/i.test(caption)}/>;
 if(Array.isArray(value))return <div className="structured-array"><div className="structured-array-heading"><h3>{t(caption)}</h3><Button type="button" variant="secondary small" data-testid={`${id}-add`} onClick={()=>{const sample=value[0]||(caption==='socials'?{network:'instagram',url:''}:caption==='legal_links'?{label:{en:'',el:''},path:'/pages/'}:{title:{en:'',el:''},description:{en:'',el:''},link:'/contact',icon:'book'});onChange([...value,typeof sample==='string'?'':structuredClone(sample)]);}}><Plus size={14}/>{t('create')}</Button></div>{value.map((item:any,i:number)=><div className="structured-array-item" key={i}
 onDragOver={event=>{if(dragged.current!==null)event.preventDefault();}}
 onDrop={event=>{if(dragged.current===null)return;event.preventDefault();const from=dragged.current;dragged.current=null;onChange(moveCmsItem(value,from,i));}}
 ><div className="array-item-tools"><span draggable className="cms-blocks-drag-handle"
 title="Drag to rearrange" aria-label="Drag to rearrange"
 onDragStart={event=>{dragged.current=i;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',String(i));}}
 onDragEnd={()=>{dragged.current=null;}}><GripVertical size={15}/>{i+1}</span>{[-1,1].map(d=><button type="button" key={d} data-testid={`${id}-${i}-${d===-1?'up':'down'}`} aria-label={t(d===-1?'move_up':'move_down')} disabled={i+d<0||i+d>=value.length} onClick={()=>{const a=[...value];[a[i],a[i+d]]=[a[i+d],a[i]];onChange(a);}}>{d===-1?<ChevronUp size={15}/>:<ChevronDown size={15}/>}</button>)}<button type="button" data-testid={`${id}-${i}-remove`} aria-label={t('delete')} onClick={()=>onChange(value.filter((_:any,n:number)=>n!==i))}><Trash2 size={15}/></button></div>{React.createElement(StructuredFields,{value:item,path:`${path}.${i}`,onChange:(v:any)=>onChange(value.map((x:any,n:number)=>n===i?v:x))})}</div>)}</div>;
 return <fieldset className="structured-object"><legend>{t(caption)}</legend>{Object.entries(value).filter(([key])=>!['id','kind','permission','version','revision','updated_at'].includes(key)).map(([key,v])=>React.createElement(StructuredFields,{key,value:v,label:key,path:path+'.'+key,onChange:(next:any)=>onChange({...value,[key]:next})}))}</fieldset>;
};