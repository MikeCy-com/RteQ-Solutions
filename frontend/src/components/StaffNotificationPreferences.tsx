import React,{useState} from 'react';
import {Bell,ShieldCheck} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {toast} from 'sonner';

type NotificationSettings={
 categories:Record<string,boolean>;
 available_categories:string[];
 mandatory_categories:string[];
 in_app_enabled:boolean;
};

const LABELS:Record<string,[string,string]>={
 communications:['Chats and messages','Συνομιλίες και μηνύματα'],
 support:['Support and customer replies','Υποστήριξη και απαντήσεις πελατών'],
 tuning:['Tuning and file services','Βελτιώσεις και υπηρεσίες αρχείων'],
 commerce:['Shop, orders and stock','Κατάστημα, παραγγελίες και απόθεμα'],
 sales:['Sales and opportunities','Πωλήσεις και ευκαιρίες'],
 finance:['Invoices and payments','Τιμολόγια και πληρωμές'],
 customers:['Customer records and licenses','Πελάτες και άδειες χρήσης'],
 remote:['Remote technical sessions','Απομακρυσμένες τεχνικές συνεδρίες'],
 content:['Website, events and marketing','Ιστότοπος, εκδηλώσεις και μάρκετινγκ'],
 ai:['AI and knowledge oversight','AI και εποπτεία γνώσης'],
};

export default function StaffNotificationPreferences({profile,onChanged}:{profile:any;onChanged:()=>Promise<void>}){
 const {user,language,error}=useApp(),el=language==='el';
 const[state,setState]=useState<NotificationSettings|null>(null);
 const[busy,setBusy]=useState(false);
 const load=()=>api<NotificationSettings>('/staff/event-notifications/preferences').then(setState).catch(error);
 useResourceEffect(()=>{void load();},[user.id]);
 const label=(en:string,greek:string)=>el?greek:en;
 const changeDelivery=async(key:'in_app'|'email',value:boolean)=>{
  if(busy)return;
  setBusy(true);
  try{
   await api('/auth/profile/notifications','PATCH',{[key]:value});
   await onChanged();
   await load();
   toast.success(label('Delivery preference saved.','Η προτίμηση παράδοσης αποθηκεύτηκε.'));
  }catch(e){error(e);}
  finally{setBusy(false);}
 };
 const change=async(key:string,value:boolean)=>{
  if(busy)return;
  setBusy(true);
  try{
   const result=await api<NotificationSettings>('/staff/event-notifications/preferences','PATCH',
    {categories:{[key]:value}});
   setState(old=>old?{...old,...result}:result);
   toast.success(label('Notification preferences saved.','Οι προτιμήσεις ειδοποιήσεων αποθηκεύτηκαν.'));
  }catch(e){error(e);}
  finally{setBusy(false);}
 };
 if(!state)return null;
 return <section className="account-section" data-testid="staff-notification-preferences">
  <div className="account-section-heading"><Bell size={20}/><div>
   <h2>{label('Work notifications','Ειδοποιήσεις εργασίας')}</h2>
   <p>{label('Only categories relevant to your current role and permissions are shown.',
     'Εμφανίζονται μόνο οι κατηγορίες που αφορούν τον τρέχοντα ρόλο και τα δικαιώματά σας.')}</p>
  </div></div>
  <div className="staff-notification-delivery">
   <label className="checkbox-label"><input type="checkbox" disabled={busy}
    data-testid="staff-notification-in-app"
    checked={profile?.notification_preferences?.in_app!==false}
    onChange={e=>void changeDelivery('in_app',e.target.checked)}/>
    {label('In-app notifications (critical alerts always remain visible)','Ειδοποιήσεις εφαρμογής (οι κρίσιμες παραμένουν ενεργές)')}
   </label>
   <label className="checkbox-label"><input type="checkbox" disabled={busy}
    data-testid="staff-notification-email"
    checked={profile?.notification_preferences?.email===true}
    onChange={e=>void changeDelivery('email',e.target.checked)}/>
    {label('Email notifications (opt-in)','Ειδοποιήσεις email (προαιρετικές)')}
   </label>
   <small>{!profile?.email_verified?
     label('Verify your email address before work notifications can be delivered.','Επιβεβαιώστε το email σας πριν την αποστολή ειδοποιήσεων.'):
     !profile?.email_delivery_available?
     label('Email delivery is not configured. This preference will apply when delivery is available.','Η παράδοση email δεν έχει ρυθμιστεί. Η προτίμηση θα ισχύσει όταν ενεργοποιηθεί.'):
     label('Only generic messages are emailed; open RTEQ OS for private details.','Αποστέλλονται μόνο γενικά μηνύματα. Ανοίξτε το RTEQ OS για ιδιωτικές λεπτομέρειες.')}
   </small>
  </div>
  {!state.in_app_enabled&&<p role="status">{label('Optional in-app notifications are switched off in your general preferences.',
    'Οι προαιρετικές ειδοποιήσεις εφαρμογής έχουν απενεργοποιηθεί από τις γενικές προτιμήσεις.')}</p>}
  <div className="staff-notification-categories">
   {state.available_categories.map(key=><label key={key} className="checkbox-label">
    <input type="checkbox" data-testid={'staff-notification-pref-'+key}
      checked={state.categories[key]!==false} disabled={busy}
      onChange={e=>void change(key,e.target.checked)}/>
    {LABELS[key]?.[el?1:0]||key.replaceAll('_',' ')}
   </label>)}
  </div>
  <p className="profile-notification-help"><ShieldCheck size={15}/>
   {label('Security and administrator incident alerts cannot be disabled. Changes in role or assignment immediately affect the inbox.',
     'Οι ειδοποιήσεις ασφαλείας και διαχειριστικών περιστατικών δεν απενεργοποιούνται. Οι αλλαγές ρόλου ή ανάθεσης εφαρμόζονται άμεσα.')}
  </p>
 </section>;
}
