import React,{useEffect,useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';

export const types=['car','van','truck','bus','motorcycle','agricultural','marine','construction','industrial','atv','other'];
export const categoryName=(value:string,el:boolean)=>el?(['Αυτοκίνητο','Βαν','Φορτηγό','Λεωφορείο','Μοτοσικλέτα','Γεωργικά','Θαλάσσια','Κατασκευαστικά','Βιομηχανικά','ATV','Άλλο'][types.indexOf(value)]||value):value==='atv'?'ATV':value[0]?.toUpperCase()+value.slice(1);
export function browsePath(group:string,q:string,page:number,parent='',type='',active=false){
 const params=new URLSearchParams({page:String(page)});
 if(q.trim())params.set('q',q.trim());
 if(parent)params.set('parent',parent);
 if(type)params.set('vehicle_type',type);
 if(active)params.set('active_only','true');
 return '/tuning-catalog/browse/'+group+'?'+params;
}
export function recordLabel(group:string,row:any,related:any){
 const model=group==='models'?row:related.models?.find((m:any)=>m.id===row.model_id);
 const make=related.makes?.find((m:any)=>m.id===model?.make_id);
 return [make?.name,model?.name,group==='models'?'':row.name,row.generation,row.engine_code,row.manufacturer,row.model,row.unit_type].filter(Boolean).join(' · ');
}

type Props={group:string;value:string;selected?:string;parent?:string;exclude?:string;optional?:boolean;onSelect:(row:any)=>void};
export default function VehiclePicker({group,value,selected,parent='',exclude,optional,onSelect}:Props){
 const {language}=useApp();const el=language==='el';
 const [page,setPage]=useState(1),[query,setQuery]=useState(''),[data,setData]=useState<any>(null),[failed,setFailed]=useState(false);
 const [choice,setChoice]=useState<any>(null);
 useEffect(()=>{
  let active=true;setData(null);setFailed(false);
  if(group==='control_units'&&!parent)return;
  const timer=setTimeout(()=>api(browsePath(group,query,page,parent,'',true)).then(rows=>{if(active)setData(rows);})
    .catch(()=>{if(active)setFailed(true);}),query?220:0);
  return ()=>{active=false;clearTimeout(timer);};
 },[group,query,page,parent]);
 const options=(data?.items||[]).filter((r:any)=>r.id!==exclude);
 return <span className="vehicle-picker">
  <input type="search" aria-label={el?'Αναζήτηση':'Search catalogue'} value={query} placeholder={el?'Αναζήτηση…':'Search…'} onChange={e=>{setQuery(e.target.value);setPage(1);}}/>
  <select value={value||''} required={!optional} onChange={event=>{
   const row=options.find((r:any)=>r.id===event.target.value);
   setChoice(row?{id:row.id,label:recordLabel(group,row,data.related)}:null);onSelect(row);
  }}>
   <option value="">{optional?(el?'Οποιοδήποτε':'Any / not specified'):(el?'Επιλογή':'Select…')}</option>
   {value&&!options.some((r:any)=>r.id===value)&&<option value={value}>{choice?.id===value?choice.label:selected||value}</option>}
   {options.map((r:any)=><option key={r.id} value={r.id}>{recordLabel(group,r,data.related)}</option>)}
  </select>
  {failed&&<small role="alert">{el?'Αποτυχία αναζήτησης':'Search failed'}</small>}
  {data?.total>data?.page_size&&<span><button type="button" className="text-link" disabled={page<=1} onClick={()=>setPage(page-1)}>←</button> {page} / {Math.ceil(data.total/data.page_size)} <button type="button" className="text-link" disabled={page*data.page_size>=data.total} onClick={()=>setPage(page+1)}>→</button></span>}
 </span>;
}
