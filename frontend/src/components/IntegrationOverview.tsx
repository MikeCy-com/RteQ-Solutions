import React,{useState} from 'react';
import {Link} from 'react-router-dom';
import {ArrowUpRight,BrainCircuit,Database,HardDrive,Mail,Monitor,ShieldCheck,CreditCard} from 'lucide-react';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {Badge,Button} from './Elements';
import {InlineError} from './InlineError';
import AiSettings from '../pages/AiSettings';
import {AI_ADMIN_ROOT,KNOWLEDGE_BASE} from '../ai-paths';
import '../administration-integrations.css';

const integrationPath=(key:string)=>`/workspace/settings?tab=integrations&integration=${key}`;

export function IntegrationOverview(){
 const{language,user}=useApp(),el=language==='el';
 const[capabilities,setCapabilities]=useState<any>(null),[failure,setFailure]=useState<any>(null),[version,setVersion]=useState(0);
 useResourceEffect(()=>{let active=true;setFailure(null);api('/capabilities').then(result=>{if(active)setCapabilities(result);}).catch(error=>{if(active)setFailure(error);});return()=>{active=false;};},[version]);
 const can=(permission:string)=>user.permissions.includes(permission);
 const cards=[
  {key:'ai',title:el?'AI και βάση γνώσεων':'AI & Knowledge',icon:BrainCircuit,description:el?'Πάροχοι AI, μοντέλα, πολιτική απαντήσεων και βάση γνώσεων.':'AI providers, models, answer policy and knowledge content.',links:[
   ...(can('settings.write')&&can('ai.manage')?[{label:el?'Ρυθμίσεις AI':'AI settings',path:integrationPath('ai')}]:[]),
   ...(can('knowledge.write')?[{label:el?'Βάση γνώσεων':'Knowledge base',path:KNOWLEDGE_BASE}]:[]),
   ...(can('ai.use')?[{label:el?'Βοηθός AI':'AI assistant',path:AI_ADMIN_ROOT}]:[])]},
  {key:'invites',title:el?'Πύλη πελατών και προσκλήσεις':'Customer portal & invitations',icon:Mail,
    description:el?'Ενεργοποίηση εισαγόμενων επιχειρήσεων με προσωπικούς συνδέσμους.':'Claim existing CRM businesses through secure personal invitation links.',
    links:(user.roles||[]).some((role:string)=>['admin','super_admin'].includes(role))?[{label:el?'Διαχείριση προσκλήσεων':'Invitation settings',path:integrationPath('invitations')}]:[]},
  {key:'downloads',title:el?'Εγκατάσταση εφαρμογών':'App downloads',icon:Monitor,
    description:el?'Σύνδεσμοι Windows POS και εφαρμογής τεχνικού μόνο μετά από έγκριση.':'Verified Windows POS and technician app release links, only when approved.',
    links:can('customer.read')||can('pos.read')||can('pos.sell')?[{label:el?'Λήψεις RTEQ':'RTEQ downloads',path:integrationPath('downloads')}]:[]},
  {key:'email',title:el?'Email και παράδοση':'Email & delivery',icon:Mail,description:el?'Κατάσταση του SMTP relay, ουρά παράδοσης και επαναλήψεις.':'SMTP relay readiness, delivery queue and retries.',links:can('settings.write')?[{label:el?'Παράδοση email':'Email delivery',path:integrationPath('email_outbox')}]:[]},
  {key:'scanner',title:el?'Έλεγχος αρχείων':'File scanning',icon:ShieldCheck,description:el?'Ελέγξτε τον σαρωτή και τις εργασίες ελέγχου αρχείων.':'Check scanner readiness and file scan jobs.',links:can('settings.write')?[{label:el?'Έλεγχοι αρχείων':'File scans',path:integrationPath('file_scans')}]:[]},
  {key:'private_storage',title:el?'Ιδιωτική αποθήκευση':'Private file storage',icon:HardDrive,description:el?'Προστατευμένα αρχεία και έλεγχος διατήρησης.':'Protected file storage and retention review.',links:can('settings.write')?[{label:el?'Διατήρηση αρχείων':'File retention',path:integrationPath('file_retention')}]:[]},
  {key:'remote',title:'TeamViewer',icon:Monitor,description:el?'Η σύνδεση απαιτεί επαληθευμένο πάροχο και συναίνεση πελάτη.':'Connection requires verified provider setup and customer consent.',links:can('remote.read')||can('remote.manage')?[{label:el?'Απομακρυσμένες συνεδρίες':'Remote sessions',path:'/workspace/remote'}]:[]},
  {key:'card_payments',title:el?'Πάροχοι πληρωμών':'Payment providers',icon:CreditCard,description:el?'Η ετοιμότητα πληρωμών και οι σχετικές ροές ανήκουν στη Λογιστική.':'Payment readiness and provider workflows are managed in Accounting.',links:can('payments.events.view')?[{label:el?'Πάροχοι πληρωμών':'Payment providers',path:'/workspace/payments'}]:[]},
  {key:'transactions',title:el?'Συναλλαγές βάσης δεδομένων':'Database transactions',icon:Database,description:el?'Ετοιμότητα υποδομής για ατομικές συναλλαγές. Οι εγκρίσεις παραμένουν ξεχωριστές.':'Infrastructure readiness for atomic transactions. Business approvals remain separate.',links:[]},
 ];
 return <section className="integration-overview" data-testid="integration-overview">
  <div className="integration-overview-heading"><div><h2>{el?'Ενσωματώσεις και ρυθμίσεις':'Integrations & settings'}</h2><p>{el?'Ανοίξτε κάθε ενσωμάτωση από τις καρτέλες ή τους παρακάτω συνδέσμους.':'Open each integration through its tab or the links below.'}</p></div><Button variant="secondary small" disabled={!capabilities&&!failure} onClick={()=>setVersion(value=>value+1)}>{el?'Ανανέωση':'Refresh'}</Button></div>
  <InlineError error={failure} id="integration-overview-error"/>
  {!capabilities&&!failure&&<p role="status">{el?'Έλεγχος ενσωματώσεων…':'Checking integrations…'}</p>}
  <div className="integration-directory">{cards.map(card=><article key={card.key} data-testid={`integration-card-${card.key}`}>
   <header><card.icon size={23}/>{capabilities?<Badge value={capabilities[card.key]?'active':'inactive'}/>:<span>{el?'Δεν ελέγχθηκε':'Not checked'}</span>}</header>
   <h3>{card.title}</h3><p>{card.description}</p>
   <footer>{card.links.map(link=><Link className="btn secondary small" key={link.path} to={link.path}>{link.label}<ArrowUpRight size={14}/></Link>)}{!card.links.length&&<small>{el?'Οι ρυθμίσεις υποδομής διαχειρίζονται στον διακομιστή.':'Infrastructure configuration is managed on the server.'}</small>}</footer>
  </article>)}</div>
 </section>;
}

export function AIIntegrationSettings(){
 const{language,user,t}=useApp(),el=language==='el';
 return <section data-testid="ai-integration-settings">
  <div className="integration-overview-heading"><div><h2>{el?'AI και βάση γνώσεων':'AI & Knowledge'}</h2><p>{t('ai_no_universal_fallback')}</p></div></div>
  <nav className="integration-workflow-links" aria-label={el?'Ροές AI':'AI workflows'}>
   {user.permissions.includes('knowledge.write')&&<Link className="btn secondary small" to={KNOWLEDGE_BASE}>{el?'Διαχείριση βάσης γνώσεων':'Manage knowledge base'}</Link>}
   {user.permissions.includes('ai.use')&&<Link className="btn secondary small" to={AI_ADMIN_ROOT}>{el?'Άνοιγμα βοηθού AI':'Open AI assistant'}</Link>}
   {user.permissions.includes('ai.use')&&<Link className="btn secondary small" to={AI_ADMIN_ROOT+'/connectors'}>{el?'Συνδέσεις AI και δραστηριότητα':'AI connectors & activity'}</Link>}
  </nav>
  <AiSettings embedded/>
 </section>;
}
