import React,{useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import './device-matches.css';

export default function DeviceMatches({cid,product}:{cid?:string;product?:string}){
 const {language,local}=useApp();
 const [list,setList]=useState<any[]>([]);
 const el=language==='el';
 const path=cid?'/shop/device-matches/'+encodeURIComponent(cid):product?'/shop/compatible/'+encodeURIComponent(product):'';
 useEffect(()=>{
  let live=true;setList([]);
  if(path)api(path).then(rows=>{if(live&&Array.isArray(rows))setList(rows);}).catch(()=>{});
  return ()=>{live=false;};
 },[path]);
 if(!list.length)return null;
 return <section className="device-matches" data-testid="device-matches">
  <h3>{cid?(el?'Για τα εργαλεία σας':'For your registered tools'):(el?'Συμβατά προϊόντα':'Compatible products and bundles')}</h3>
  <div>{list.map(row=><Link key={row.id} to={(el?'/el':'')+'/products/'+encodeURIComponent(row.slug)}>
   {row.image&&<img loading="lazy" src={row.image} alt=""/>}
   <span><strong>{local(row.title)}</strong>{row.tools?.length>0&&<small>{row.tools.join(' · ')}</small>}
    {row.product_type==='bundle'&&<small>{el?'Πακέτο · Ζητήστε προσφορά':'Bundle · Request a quote'}</small>}
   </span></Link>)}</div>
 </section>;
}