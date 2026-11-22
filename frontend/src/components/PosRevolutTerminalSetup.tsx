import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice,Badge} from './Elements';

export default function PosRevolutTerminalSetup({registers,reload,connected}:{
 registers:any[];reload:()=>Promise<any>;connected:boolean
}){
 const{language,error}=useApp(),el=language==='el';
 const[registerId,setRegisterId]=useState('');
 const[locationId,setLocationId]=useState('');
 const[devices,setDevices]=useState<any[]>([]);
 const[selectedDevice,setSelectedDevice]=useState('');
 const[reason,setReason]=useState('Connect Revolut Terminal');
 const[busy,setBusy]=useState(false),[queried,setQueried]=useState(false);
 const[status,setStatus]=useState<any>(null);
 const current=registers.find(item=>item.id===registerId);
 const lookup=async()=>{
  setBusy(true);setQueried(false);setDevices([]);setSelectedDevice('');
  try{const result=await api('/pos/revolut/locations/'+encodeURIComponent(locationId.trim())+'/terminals');
   setDevices(result.terminals||[]);setQueried(true);
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const bind=async()=>{
  if(!current||!selectedDevice)return;setBusy(true);
  try{await api('/pos/terminals/'+encodeURIComponent(current.id)+'/revolut-binding','PUT',{
    location_id:locationId.trim(),provider_terminal_id:selectedDevice,revision:current.revision,reason:reason.trim()
   });await reload();setQueried(false);setDevices([]);setSelectedDevice('');
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const unbind=async()=>{
  if(!current)return;setBusy(true);
  try{await api('/pos/terminals/'+encodeURIComponent(current.id)+'/revolut-unbind','POST',{
    revision:current.revision,reason:reason.trim()
   });await reload();setStatus(null);setQueried(false);setDevices([]);
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const inspect=async()=>{
  if(!current)return;setBusy(true);
  try{setStatus(await api('/pos/terminals/'+encodeURIComponent(current.id)+'/revolut-status'));}
  catch(e){error(e);}finally{setBusy(false);}
 };
 return <section className="pos-panel pos-revolut-setup" data-testid="pos-revolut-setup">
  <div className="pos-section-title"><div><h2>{el?'Τερματικό καρτών Revolut':'Revolut card terminal'}</h2>
   <p>{el?'Σύνδεση Revolut Terminal με ταμείο RTEQ POS':'Pair a Revolut Terminal with an RTEQ POS register'}</p>
  </div></div>
  <Notice>{el
   ?'Η σύνδεση χρησιμοποιεί Revolut Terminal σε λειτουργία Pay at Counter μέσω Merchant API. Το Revolut Reader δεν υποστηρίζει απευθείας σύνδεση μέσω αυτού του API. Οι χρεώσεις και οι νόμιμες αποδείξεις παραμένουν κλειδωμένες μέχρι την έγκριση του POS.'
   :'This connects Revolut Terminal in Pay at Counter mode via the Merchant API. Revolut Reader is not directly supported through this API. Card charging and legal receipts remain locked until POS launch approval.'}</Notice>
  <div className="pos-revolut-fields">
   <Field label={el?'Ταμείο RTEQ':'RTEQ register'}><select data-testid="pos-revolut-register" value={registerId}
    onChange={e=>{setRegisterId(e.target.value);setStatus(null);setQueried(false);setDevices([]);}}>
    <option value="">{el?'Επιλογή ταμείου':'Select register'}</option>
    {registers.filter(item=>item.status==='active').map(item=><option key={item.id} value={item.id}>{item.location_name} · {item.name}</option>)}
   </select></Field>
   <Field label={el?'Αναγνωριστικό τοποθεσίας Revolut':'Revolut Merchant location ID'}>
    <input data-testid="pos-revolut-location" value={locationId}
     onChange={e=>{setLocationId(e.target.value);setQueried(false);setDevices([]);}}
     placeholder="00000000-0000-0000-0000-000000000000" maxLength={36}/>
   </Field>
   <Button type="button" variant="secondary small" data-testid="pos-revolut-discover"
    disabled={!connected||busy||!registerId||!(/^[0-9a-f-]{36}$/i.test(locationId.trim()))}
    onClick={()=>void lookup()}>{el?'Εύρεση τερματικών':'Find terminals'}</Button>
   {queried&&<Field label={el?'Διαθέσιμα τερματικά':'Merchant terminals'}>
    <select data-testid="pos-revolut-device" value={selectedDevice} onChange={e=>setSelectedDevice(e.target.value)}>
      <option value="">{el?'Επιλογή Revolut Terminal':'Select Revolut Terminal'}</option>
      {devices.map(device=><option key={device.id} value={device.id}>{device.name} · {device.online?(el?'Συνδεδεμένο':'Online'):(el?'Εκτός σύνδεσης':'Offline')}</option>)}
    </select></Field>}
   {queried&&devices.length===0&&<p>{el?'Δεν βρέθηκαν τερματικά Pay at Counter.':'No Pay at Counter terminals found for this merchant location.'}</p>}
   <Field label={el?'Αιτιολογία αλλαγής':'Audit reason'}><input data-testid="pos-revolut-reason" value={reason} maxLength={500}
      onChange={e=>setReason(e.target.value)}/></Field>
  </div>
  {current?.revolut_terminal_id&&<p data-testid="pos-revolut-paired">{el?'Συνδεδεμένο':'Paired'}: <strong>{current.revolut_terminal_name||'Revolut Terminal'}</strong>{' · '}{current.revolut_terminal_id}</p>}
  {status&&<p data-testid="pos-revolut-status" role="status"><Badge value={status.connected?'active':'draft'}/>
    {' '}{status.connected?(el?'Συνδεδεμένο':'Connected'):(el?'Εκτός σύνδεσης':'Offline')}
    {' · '}{status.terminal_name||'Revolut Terminal'}
    {' · '}{el?'Οι χρεώσεις δεν έχουν ενεργοποιηθεί':'Payments not yet enabled'}</p>}
  <div className="pos-revolut-actions">
   <Button type="button" data-testid="pos-revolut-bind" disabled={!connected||busy||!selectedDevice||reason.trim().length<3}
      onClick={()=>void bind()}>{el?'Σύνδεση τερματικού':'Pair terminal'}</Button>
   <Button type="button" variant="secondary small" data-testid="pos-revolut-check" disabled={!connected||busy||!current}
      onClick={()=>void inspect()}>{el?'Έλεγχος σύνδεσης':'Check connection'}</Button>
   <Button type="button" variant="secondary small" data-testid="pos-revolut-unbind" disabled={!connected||busy||!current?.revolut_terminal_id||reason.trim().length<3}
      onClick={()=>void unbind()}>{el?'Αποσύνδεση':'Unpair'}</Button>
  </div>
 </section>;
}
