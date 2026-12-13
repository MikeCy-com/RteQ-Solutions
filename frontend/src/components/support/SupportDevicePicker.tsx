import React,{useMemo,useState} from 'react';
import {Link} from 'react-router-dom';
import {useApp} from '../../context';
import {Badge,Button,Field} from '../Elements';

type Device={id:string;name:string;brand?:string;sku?:string;serial_hint?:string};
type Preview={id:string;ticket_no?:string;subject:string;status:string};
const label=(device:Device)=>[device.name,device.brand,device.sku,device.serial_hint].filter(Boolean).join(' · ');
const normalize=(value:string)=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/ς/g,'σ');

export function SupportDevicePicker({tools,value,busy,onChange}:{
 tools:Device[];value:string;busy:boolean;onChange:(id:string)=>void;
}){
 const {language,t}=useApp();
 const el=language==='el';
 const [query,setQuery]=useState('');
 const matches=useMemo(()=>{
  const words=normalize(query).trim().split(/\s+/).filter(Boolean);
  if(!words.length)return tools;
  return tools.filter(tool=>{
   const text=normalize(label(tool));
   return words.every(word=>text.includes(word));
  });
 },[tools,query]);
 const current=value&&!matches.some(row=>row.id===value)?tools.find(row=>row.id===value):undefined;
 return <div className="support-device-picker">
  {tools.length>1&&<div className="device-filter">
   <Field label={el?'Αναζήτηση συσκευής':'Find a device'}>
    <input type="search" data-testid="ticket-device-search" autoComplete="off" maxLength={100}
     placeholder={el?'Όνομα, μάρκα, SKU ή τέλος σειριακού':'Name, brand, SKU or serial ending'}
     disabled={busy} value={query} onChange={event=>setQuery(event.target.value)}/>
   </Field>
   {query&&<Button type="button" variant="secondary small" onClick={()=>setQuery('')}>{el?'Καθαρισμός':'Clear search'}</Button>}
  </div>}
  {query&&<small role="status" data-testid="device-match-count">
   {matches.length?(el?'Αποτελέσματα':'Matches')+' · '+matches.length+' / '+tools.length:
    (el?'Δεν βρέθηκε συσκευή. Δοκιμάστε τα τελευταία ψηφία του σειριακού.':'No devices match. Try the last digits of the serial number.')}
   {current&&(el?' Η επιλεγμένη συσκευή δεν άλλαξε.':' Your selected device is unchanged.')}
  </small>}
  <Field label={el?'1. Επιλέξτε εργαλείο':'1. Select your tool'}>
   <select data-testid="ticket-tool" disabled={busy||(!matches.length&&!current)} value={value}
    onChange={event=>{setQuery('');onChange(event.target.value);}}>
    <option value="">{busy?t('loading'):el?'Επιλέξτε συσκευή':'Choose a device'}</option>
    {current&&<option value={current.id}>{el?'Τρέχουσα':'Current'} · {label(current)}</option>}
    {matches.map(tool=><option key={tool.id} value={tool.id}>{label(tool)}</option>)}
   </select>
  </Field>
 </div>;
}

export function DeviceRequests({rows,more}:{rows:Preview[];more:boolean}){
 const el=useApp().language==='el';
 if(!rows?.length)return null;
 return <section className="support-device-requests" data-testid="device-open-requests">
  <h2>{el?'Εκκρεμή αιτήματα για τη συσκευή':'Open requests for this device'}</h2>
  <p>{el?'Ανοίξτε ένα υπάρχον αίτημα αν αφορά το ίδιο θέμα.':'If this is the same issue, open the existing request.'}</p>
  <ul>{rows.map(row=><li key={row.id}>
   <Link to={'/portal/support/'+encodeURIComponent(row.id)} className="text-link">
    {row.ticket_no&&<span className="mono">{row.ticket_no} · </span>}{row.subject}
   </Link>
   <Badge value={row.status}/>
  </li>)}</ul>
  {more&&<Link className="text-link" to="/portal/support">{el?'Περισσότερα αιτήματα':'View more requests'} →</Link>}
 </section>;
}
