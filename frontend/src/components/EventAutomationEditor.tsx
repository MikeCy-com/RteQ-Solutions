import React,{useState} from 'react';
import {Plus,Save,Trash2,Mail,Clock3,ShieldCheck} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import '../event-automations.css';

type Locale={en:string;el:string};
type Step={id:string;kind:'operational'|'marketing';channel:'email'|'sms';enabled:boolean;offset_hours:number;subject:Locale;body:Locale};
type Configuration={event_id:string;revision:number;steps:Step[]};
const TOKEN_HELP='{{name}}, {{event}}, {{location}}, {{date}}, {{time}}, {{business}}';

/** Edit one event's operational message sequence; promotional sending is intentionally gated. */
export default function EventAutomationEditor({eventId}:{eventId:string}){
 const {language,error,user}=useApp();
 const el=language==='el';
 const [data,setData]=useState<Configuration|null>(null);
 const [saving,setSaving]=useState(false);
 const [message,setMessage]=useState('');
 const [preview,setPreview]=useState<string|null>(null);
 const [delivery,setDelivery]=useState<any>(null);
 const canEdit=user?.permissions?.includes('marketing.write');
 const load=()=>Promise.all([api('/marketing/event-automations/'+encodeURIComponent(eventId)),api('/marketing/event-automations/'+encodeURIComponent(eventId)+'/deliveries')])
   .then(([result,status]:[Configuration,any])=>{setData(result);setDelivery(status);setMessage('');}).catch(error);
 useResourceEffect(()=>{if(eventId&&canEdit)load();},[eventId,canEdit]);
 if(!canEdit)return <p>{el?'Απαιτείται πρόσβαση marketing.':'Marketing permission is required.'}</p>;
 if(!data)return <p role="status">{el?'Φόρτωση αυτοματισμών…':'Loading event automations…'}</p>;
 const patch=(index:number,changes:Partial<Step>)=>setData({...data,steps:data.steps.map((s,i)=>index===i?{...s,...changes}:s)});
 const localized=(value:Locale,k:'en'|'el',v:string)=>({...value,[k]:v});
 const add=()=>{const id='reminder_'+Date.now().toString(36);setData({...data,steps:[...data.steps,{
  id,kind:'operational',channel:'email',enabled:false,offset_hours:2,
  subject:{en:'A reminder about {{event}}',el:'Υπενθύμιση για {{event}}'},
  body:{en:'Hello {{name}}, your session is {{date}} at {{time}} in {{location}}.',
        el:'Γεια σας {{name}}, η συνάντησή σας είναι {{date}} στις {{time}} στην τοποθεσία {{location}}.'}
 }]});};
 const save=async()=>{setSaving(true);setMessage('');try{
  const result:Configuration=await api('/marketing/event-automations/'+encodeURIComponent(eventId),'PUT',{
   revision:data.revision,steps:data.steps
  });
  setData(result);setMessage(el?'Οι αλλαγές αποθηκεύτηκαν.':'Automation changes saved.');
 }catch(e){error(e);}finally{setSaving(false);}};
 return <section className="event-automation-editor" data-testid="event-automation-editor">
  <header><div><h3>{el?'Αυτοματισμοί εκδήλωσης':'Event automations'}</h3>
   <p>{el?'Προσωποποιημένα μηνύματα για επιβεβαιωμένες εγγραφές στην εκδήλωση και την επιλεγμένη τοποθεσία/ώρα.':'Personalized messages tied to actual event registrations and each selected location/time.'}</p></div>
   <span className="event-automation-revision">v{data.revision}</span>
  </header>
  {delivery&&<section className="event-automation-delivery-summary" data-testid="event-automation-delivery"><strong>{el?'Κατάσταση παράδοσης':'Delivery status'}: {delivery.email_send_enabled?(el?'Ενεργό email':'Email enabled'):(el?'Ανενεργό email':'Email disabled')}</strong><span>{el?'Συνολικά μηνύματα στη ροή':'Total queued records'}: {delivery.total||0}</span>{Object.entries(delivery.recent_status_counts||{}).map(([status,count])=><span key={status}>{status}: {String(count)}</span>)}<button type="button" onClick={load}>{el?'Ανανέωση':'Refresh'}</button></section>}
  <div className="event-automation-safety"><ShieldCheck size={18}/><p>{el?'Η αποστολή email απαιτεί ενεργό SMTP και ξεχωριστή έγκριση στον server. Τα διαφημιστικά SMS και email δεν αποστέλλονται χωρίς επαληθευμένη συγκατάθεση.':'Email delivery needs verified SMTP and a separate server-side approval switch. Promotional email and SMS stay blocked without verified marketing consent.'}</p></div>
  <p className="event-automation-variables">{el?'Διαθέσιμες μεταβλητές':'Available variables'}: <code>{TOKEN_HELP}</code>. {el?'Χρησιμοποιούνται στοιχεία από την πραγματική εγγραφή.':'Values always come from the actual registration.'}</p>
  {data.steps.map((step,i)=><article key={step.id} data-testid={'event-automation-step-'+step.id} className="event-automation-step">
   <div className="event-automation-step-heading"><div><Mail size={18}/><strong>{step.id.replaceAll('_',' ')}</strong><span>{step.kind==='marketing'?(el?'MARKETING · ΠΡΟΣΧΕΔΙΟ':'MARKETING · DRAFT'):(el?'ΕΝΗΜΕΡΩΣΗ ΕΓΓΡΑΦΗΣ':'REGISTRATION NOTICE')}</span></div>
    {data.steps.length>1&&<button type="button" aria-label={el?'Αφαίρεση βήματος':'Remove step'} onClick={()=>setData({...data,steps:data.steps.filter((_,j)=>j!==i)})}><Trash2 size={16}/></button>}</div>
   <div className="event-automation-controls"><label><input type="checkbox" checked={step.enabled} disabled={step.kind==='marketing'||step.channel==='sms'} onChange={e=>patch(i,{enabled:e.target.checked})}/>{el?'Ενεργό βήμα':'Step enabled'}</label>
   <label><Clock3 size={15}/>{el?'Ώρες πριν από την έναρξη (0 = άμεσα)':'Hours before session (0 = immediate)'}<input type="number" min={0} max={720} value={step.offset_hours} onChange={e=>patch(i,{offset_hours:Number(e.target.value)})}/></label></div>
   {(['en','el'] as const).map(locale=><div key={locale} className="event-automation-language"><span>{locale==='en'?'ENGLISH':'ΕΛΛΗΝΙΚΑ'}</span>
    <label>{el?'Θέμα':'Subject'}<input maxLength={200} value={step.subject[locale]||''} onChange={e=>patch(i,{subject:localized(step.subject,locale,e.target.value)})}/></label>
    <label>{el?'Μήνυμα':'Message'}<textarea rows={5} maxLength={5000} value={step.body[locale]||''} onChange={e=>patch(i,{body:localized(step.body,locale,e.target.value)})}/></label>
   </div>)}
   <button type="button" className="event-automation-preview" onClick={()=>setPreview(preview===step.id?null:step.id)}>{el?'Προεπισκόπηση προτύπου':'Preview template'}</button>
   {preview===step.id&&<pre className="event-automation-template-preview">{step.subject[el?'el':'en']+'\n\n'+step.body[el?'el':'en']}</pre>}
  </article>)}
  <div className="event-automation-actions"><button type="button" disabled={data.steps.length>=10||saving} onClick={add}><Plus size={17}/>{el?'Νέα υπενθύμιση':'Add reminder'}</button>
   <button type="button" data-testid="event-automation-save" disabled={saving} onClick={save}><Save size={17}/>{saving?(el?'Αποθήκευση…':'Saving…'):(el?'Αποθήκευση ροής':'Save workflow')}</button></div>
  {message&&<p role="status">{message}</p>}
 </section>;
}
