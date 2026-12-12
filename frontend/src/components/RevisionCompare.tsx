import React,{useState} from 'react';
import {useApp} from '../context';
import './editor-tools.css';

const omit=new Set(['_id','publication','created_by','updated_by','updated_at','created_at','revision','version','actor_id','record_version','id','sku_keys','barcode_keys']);
export function changesBetween(before:any,after:any){
 const rows:{field:string;before:string;after:string}[]=[];
 const show=(v:any):string=>v===undefined?'—':v===''?'“”':typeof v==='string'?v:JSON.stringify(v);
 function visit(a:any,b:any,path:string){
  if(a===b)return;
  const object=(v:any)=>v!==null&&typeof v==='object';
  if((object(a)&&object(b)&&Array.isArray(a)===Array.isArray(b))||
    (a===undefined&&object(b))||(b===undefined&&object(a))){
   const keys=Array.from(new Set([...Object.keys(a||{}),...Object.keys(b||{})]));
   if(keys.length){
    for(const k of keys){
     if(!path&&omit.has(k))continue;
     const name=/^\d+$/.test(k)?'#'+(Number(k)+1):k.replaceAll('_',' ');
     visit(a?.[k],b?.[k],path?path+' › '+name:name);
    }
    return;
   }
  }
  if(show(a)!==show(b)||typeof a!==typeof b)rows.push({field:path,before:show(a),after:show(b)});
 }
 visit(before,after,'');
 return rows;
}

export function Difference({before,after}:{before:any;after:any}){
 const el=useApp().language==='el';
 const changes=changesBetween(before,after);
 if(!changes.length)return <p>{el?'Δεν υπάρχουν διαφορές περιεχομένου.':'No content differences.'}</p>;
 return <div className="editor-diff" tabIndex={0}><table>
  <thead><tr><th>{el?'Πεδίο':'Field'}</th><th>{el?'Πριν':'Before'}</th><th>{el?'Μετά':'After'}</th></tr></thead>
  <tbody>{changes.map((row,i)=><tr key={i}><th scope="row">{row.field}</th><td>{row.before}</td><td>{row.after}</td></tr>)}</tbody>
 </table></div>;
}

export default function RevisionCompare({history,current,presentation=false}:{history:any[];current:any;presentation?:boolean}){
 const el=useApp().language==='el';
 const [from,setFrom]=useState(1),[to,setTo]=useState(0);
 if(!history.length||!current)return null;
 const rows=[{snapshot:current},...history];
 const get=(i:number)=>presentation?rows[i]?.snapshot?.draft:rows[i]?.snapshot;
 const picker=(label:string,value:number,set:(n:number)=>void)=><label>{label}
  <select value={value} onChange={event=>set(Number(event.target.value))}>
   {rows.map((r,i)=><option value={i} key={i}>{i?'':(el?'Τρέχον':'Current')+' · '}v{r.snapshot?.revision??r.snapshot?.version??'?'}{r.created_at?' · '+new Date(r.created_at).toLocaleString(el?'el-GR':'en-GB'):''}</option>)}
  </select></label>;
 return <section className="editor-compare" data-testid="revision-compare">
  <h3>{el?'Σύγκριση εκδόσεων':'Compare revisions'}</h3>
  <div>{picker(el?'Πριν':'Before',from,setFrom)}{picker(el?'Μετά':'After',to,setTo)}</div>
  <Difference before={get(from)} after={get(to)}/>
 </section>;
}
