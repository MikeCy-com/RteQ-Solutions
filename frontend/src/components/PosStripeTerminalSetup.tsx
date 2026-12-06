import React,{useState} from 'react';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice} from './Elements';

export default function PosStripeTerminalSetup({registers,reload,connected}:{registers:any[];reload:()=>Promise<any>;connected:boolean}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [id,setId]=useState(''),[location,setLocation]=useState(''),[reason,setReason]=useState(''),[busy,setBusy]=useState(false);
 const current=registers.find(r=>r.id===id);
 const save=async(e:React.FormEvent)=>{e.preventDefault();if(!current||busy)return;setBusy(true);try{
 await api('/pos/terminals/'+encodeURIComponent(current.id)+'/stripe-binding','PUT',{revision:current.revision,location_id:location.trim(),reason:reason.trim()});await reload();
 }catch(e){error(e);}finally{setBusy(false);}};
 return <section className="pos-panel" data-testid="pos-stripe-setup"><h2>{t('Stripe Terminal location','Τοποθεσία Stripe Terminal')}</h2><Notice>{t('Cyprus Tap to Pay requires a compatible native mobile staff application. Binding the location does not activate mobile collection. Close the shift before switching providers.','Το Tap to Pay στην Κύπρο απαιτεί συμβατή εφαρμογή προσωπικού για κινητό. Η σύνδεση τοποθεσίας δεν ενεργοποιεί είσπραξη. Κλείστε τη βάρδια πριν αλλάξετε πάροχο.')}</Notice>
 <form onSubmit={save}><Field label={t('Register','Ταμείο')}><select required value={id} onChange={e=>{setId(e.target.value);setLocation(registers.find(r=>r.id===e.target.value)?.stripe_location_id||'');}}><option value="">—</option>{registers.filter(r=>r.status==='active').map(r=><option key={r.id} value={r.id}>{r.name} · {r.payment_provider||'—'}</option>)}</select></Field>
 <Field label={t('Stripe Terminal location ID','Αναγνωριστικό Stripe Terminal')}><input required maxLength={200} value={location} onChange={e=>setLocation(e.target.value)} placeholder="tml_…"/></Field><Field label={t('Reason','Αιτιολογία')}><textarea required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field><Button disabled={busy||!connected||!current||!/^tml_[A-Za-z0-9_]{1,197}$/.test(location.trim())||reason.trim().length<5}>{t('Verify and bind location','Επαλήθευση και σύνδεση')}</Button></form>
 {current?.payment_provider==='stripe'&&<p>{current.stripe_location_name||current.stripe_location_id}</p>}
 </section>;
}
