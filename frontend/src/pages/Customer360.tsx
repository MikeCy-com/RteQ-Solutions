import React,{useState} from 'react';
import {Link,useParams,useSearchParams} from 'react-router-dom';
import {ArrowLeft,Pencil,Building2,MapPin} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Button,Badge,DateText,Icon} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import {CustomerForm} from '../components/CustomerOnboarding';
import {RecordForm} from '../components/customer360/RecordForm';
import {RecordsPanel} from '../components/customer360/RecordsPanel';
import {FinancePanel,money} from '../components/customer360/FinancePanel';
import LoyaltyPoints from '../components/LoyaltyPoints';
import {SettingsPanel,ConsentPanel,DocumentsPanel} from '../components/customer360/SettingsPanels';
import {LinkedPanel} from '../components/customer360/LinkedPanel';
import BusinessApprovalPanel from '../components/customer360/BusinessApprovalPanel';
import CustomerInvitePanel from '../components/customer360/CustomerInvitePanel';
import {CommunicationsPanel} from '../components/customer360/CommunicationsPanel';
import {cLabel} from '../customer360-labels';
import '../customer360.css';

const sections=['overview','business','workshop','tools','licenses','files','accounting','loyalty','support','remote','communications','vehicles','documents','consent','notes','activity','settings'];
const groups=[
 {id:'customer',label:{en:'CUSTOMER & ASSETS',el:'ΠΕΛΑΤΗΣ & ΕΡΓΑΛΕΙΑ'},sections:['overview','business','workshop','tools','licenses','vehicles','documents']},
 {id:'operations',label:{en:'SERVICE OPERATIONS',el:'ΕΡΓΑΣΙΕΣ & ΥΠΗΡΕΣΙΕΣ'},sections:['files','support','remote','communications']},
 {id:'finance',label:{en:'FINANCE',el:'ΟΙΚΟΝΟΜΙΚΑ'},sections:['accounting','loyalty']},
 {id:'management',label:{en:'ADMINISTRATION',el:'ΔΙΑΧΕΙΡΙΣΗ'},sections:['consent','notes','activity','settings']},
];
const groupFor=(section:string)=>groups.find(g=>g.sections.includes(section))?.id||'customer';
const licenseKinds=['updates','support-licenses','subscriptions'];
const licenseDescription:Record<string,{en:string;el:string}>={
 updates:{en:'Software-update access for a specific purchased tool. This does not grant technical support.',
          el:'Πρόσβαση στις ενημερώσεις λογισμικού συγκεκριμένου εργαλείου. Δεν παρέχει τεχνική υποστήριξη.'},
 'support-licenses':{en:'Technical assistance and remote-support eligibility. Independent from software updates.',
          el:'Δικαίωμα τεχνικής και απομακρυσμένης υποστήριξης, ανεξάρτητο από τις ενημερώσεις.'},
 subscriptions:{en:'Other recurring services. Keep these separate from update and support entitlements.',
          el:'Άλλες επαναλαμβανόμενες υπηρεσίες, ξεχωριστά από τις άδειες ενημερώσεων και υποστήριξης.'}
};
const iconFor:Record<string,string>={overview:'layout',workshop:'building',business:'building',tools:'wrench',licenses:'book',files:'files',accounting:'receipt',loyalty:'wallet',support:'headset',remote:'monitor',communications:'message',vehicles:'car',documents:'files',consent:'megaphone',notes:'book',activity:'chart',settings:'settings'};
export default function Customer360(){
 const{id:cid}=useParams();const[params,setParams]=useSearchParams();const{language,user}=useApp();const L=(k:string)=>k==='workshop'?(language==='el'?'Πρόσβαση συνεργείου':'Workshop access'):cLabel(k,language);
 const[d,setD]=useState<any>(null),[error,setError]=useState<any>(null),[version,setVersion]=useState(0),[options,setOptions]=useState<any>({}),[edit,setEdit]=useState(false),[editor,setEditor]=useState<any>(null),[openGroup,setOpenGroup]=useState(()=>groupFor(params.get('section')||'overview')),[activity,setActivity]=useState<any[]>([]);
 const can=(p:string)=>user.permissions.includes(p);const refresh=()=>setVersion(v=>v+1);
 const tab=params.get('section')||'overview';
 const licenseTab=licenseKinds.includes(params.get('license')||'')?params.get('license')!:'updates';
 const toolFilter=params.get('tool')||'';
 const go=(k:string)=>{setOpenGroup(groupFor(k));setParams({section:k});};
 const goLicenses=(kind='updates',tool='')=>{
  setOpenGroup('customer');setParams({section:'licenses',license:kind,...(tool?{tool}:{})});
 };
 React.useEffect(()=>{setOpenGroup(groupFor(tab));},[tab,cid]);
 useResourceEffect(()=>{let current=true;setError(null);
  const load=async()=>{try{
   const data=await api(`/customers/${cid}/360`);
   if(!current)return;
   setD(data);
   // Fetch non-critical panels independently. A document service failure
   // must not hide licence selectors or the activity history.
   const requests:[string,Promise<any>][]=[['options',api(`/customers/${cid}/360/options`)]];
   if(data.domains.includes('tools'))requests.push(['tools',api(`/customers/${cid}/360/records/tools`)]);
   if(data.domains.includes('vehicles'))requests.push(['vehicles',api(`/customers/${cid}/360/records/vehicles`)]);
   if(data.domains.includes('documents'))requests.push(['documents',api(`/customers/${cid}/360/documents`)]);
   if(data.domains.includes('activity'))requests.push(['activity',api(`/customers/${cid}/360/activity`)]);
   const results=await Promise.allSettled(requests.map(entry=>entry[1]));
   if(!current)return;
   const values:any={};let partialFailure:any=null;
   results.forEach((result,index)=>{
    const kind=requests[index][0];
    if(result.status==='fulfilled')values[kind]=result.value;
    else if(!partialFailure)partialFailure=result.reason;
   });
   const{options:base={},activity:history=[],...linked}=values;
   setOptions({...base,...linked});
   setActivity(history);
   if(partialFailure)setError(partialFailure);
  }catch(e){if(current)setError(e);}};
  void load();
  return()=>{current=false;};
 },[cid,version]);
 if(!d||d.customer?.id!==cid)return <div className="c360-loading" data-testid="c360-loading"><InlineError error={error} id="c360-load-error"/>{!error&&<span className="loader"/>}</div>;
 const c=d.customer;const tabs=sections.filter(k=>k==='workshop'?can('customer.settings.write')&&d.domains.includes('business'):k==='overview'||d.domains.includes(k));const active=tabs.includes(tab)?tab:'overview';
 const onEdit=(kind:string,initial?:any)=>setEditor({kind,initial});
 return <div className="customer360" data-testid="customer360-workspace"><Link className="back-link" data-testid="c360-back" to="/workspace/customers"><ArrowLeft size={15}/>{language==='el'?'Πελάτες':'Customers'}</Link><InlineError error={error} id="c360-workspace-error"/>
 <header className="c360-header"><div className="c360-identity"><span className="c360-avatar"><Building2 size={27}/></span><div><span className="c360-eyebrow" data-testid="c360-profile-label">CUSTOMER 360°</span><h1 data-testid="c360-customer-name">{c.business_name}</h1><div className="c360-meta"><Badge value={c.status}/><span data-testid="c360-customer-type">{c.customer_type==='business'?(language==='el'?'Επιχείρηση':'Business'):c.customer_type==='individual'?(language==='el'?'Ιδιώτης':'Individual'):L('unclassified')}</span><span data-testid="c360-relationship">{L(c.owner_org_id==='rteq'?'direct':'dealer')}</span><span data-testid="c360-location"><MapPin size={13}/>{c.city} {c.country_code}</span></div></div></div>
 </header><div className="c360-header-context"><div className="c360-header-facts"><div><span>{language==='el'?'Κωδικός πελάτη':'Customer ID'}</span><strong className="c360-id" data-testid="c360-customer-id">{c.id}</strong></div><div><span>{L('primary_contact')}</span><strong data-testid="c360-primary-contact">{d.primary_contact?.name||'—'}</strong></div><div><span>{L('account_manager')}</span><strong data-testid="c360-account-manager">{d.account_manager||'—'}</strong></div><div><span>{L('default_technician_group')}</span><strong data-testid="c360-technician-group">{c.default_technician_group||'—'}</strong></div><div><span>{L('completeness')}</span><strong data-testid="c360-completeness">{d.completeness}%</strong><progress data-testid="c360-completeness-progress" aria-label={L('completeness')} max={100} value={d.completeness}/></div><div><span>{L('last_activity')}</span><strong data-testid="c360-last-activity"><DateText value={d.last_activity}/></strong></div></div>
 <div className="c360-header-totals">{['tools','active_updates','active_support','wallet_tokens'].filter(k=>k in d.summary).map(k=><span key={k} data-testid={`c360-header-${k}`}><b>{d.summary[k]??'—'}</b>{L(k)}</span>)}{d.domains.includes('accounting')&&<span data-testid="c360-header-outstanding"><b>{Object.entries(d.accounting).length?Object.entries(d.accounting).map(([cur,v]:any)=>money(v.outstanding_minor,cur,language)).join(' · '):money(0,'EUR',language)}</b>{L('outstanding_minor')}</span>}</div>
 </div>
 <div className="c360-layout"><nav className="c360-nav" aria-label="Customer sections">{groups.filter(group=>group.sections.some(k=>tabs.includes(k))).map(group=><div className="c360-nav-group" key={group.id}>
  <button type="button" data-testid={`c360-group-${group.id}`} className={'c360-group-toggle'+(openGroup===group.id?' open':'')}
   aria-expanded={openGroup===group.id} aria-controls={`c360-group-links-${group.id}`}
   onClick={()=>setOpenGroup(current=>current===group.id?'':group.id)}>
   <span>{group.label[language==='el'?'el':'en']}</span><span aria-hidden="true">{openGroup===group.id?'−':'+'}</span>
  </button>
  <div className="c360-nav-group-links" id={`c360-group-links-${group.id}`} hidden={openGroup!==group.id}>
   {group.sections.filter(k=>tabs.includes(k)).map(k=><button type="button" data-testid={`c360-nav-${k}`} className={active===k?'active':''}
    aria-current={active===k?'page':undefined} key={k} onClick={()=>go(k)}><Icon name={iconFor[k]} size={16}/>{L(k)}</button>)}
  </div>
 </div>)}</nav>
 <select className="c360-mobile-nav" data-testid="c360-section-select" aria-label="Customer section" value={active} onChange={e=>go(e.target.value)}>
 {groups.map(group=><optgroup key={group.id} label={group.label[language==='el'?'el':'en']}>
  {group.sections.filter(k=>tabs.includes(k)).map(k=><option key={k} value={k}>{L(k)}</option>)}
 </optgroup>)}</select>
 <main className="c360-content" data-testid={`c360-section-${active}`}>
 {active==='overview'&&<><div className="c360-section-top"><h2>{L('overview')}</h2><span className="c360-muted">{c.email}</span></div><div className="c360-overview-shortcuts" aria-label={language==='el'?'Γρήγορη πλοήγηση':'Quick navigation'} data-testid="c360-overview-shortcuts">
  {[
   {section:'workshop',label:L('workshop'),detail:language==='el'?'Επαφές και προσκλήσεις':'Contact permissions, invitation link or email'},
   {section:'tools',label:language==='el'?'Αγορασμένα εργαλεία':'Purchased tools',detail:language==='el'?'Σειριακοί αριθμοί και εγγυήσεις':'Serial numbers and warranties'},
   {section:'licenses',label:language==='el'?'Άδειες και ανανεώσεις':'Licences and renewals',detail:language==='el'?'Ενημερώσεις · Υποστήριξη · Συνδρομές':'Updates · Support · Subscriptions'},
   {section:'files',label:language==='el'?'Εργασίες αρχείων':'File orders',detail:language==='el'?'Επεξεργασία και ιστορικό':'Processing and history'},
   {section:'support',label:language==='el'?'Υποστήριξη':'Support',detail:language==='el'?'Αιτήματα και εκκρεμότητες':'Cases and requests'},
  ].filter(item=>tabs.includes(item.section)).map(item=><button type="button" key={item.section}
   data-testid={`c360-shortcut-${item.section}`} onClick={()=>go(item.section)}>
    <strong>{item.label}</strong><span>{item.detail}</span><ArrowLeft size={14} aria-hidden="true"/>
   </button>)}
 </div>
 <div className="c360-summary">{Object.entries(d.summary).map(([k,v]:any)=><article key={k}><Icon name={iconFor[k]||'chart'} size={18}/><span>{L(k)}</span><strong data-testid={`c360-summary-${k}`}>{v??'—'}</strong></article>)}</div>{d.domains.includes('activity')&&<><div className="c360-section-top"><h2>{L('activity')}</h2><Button variant="secondary small" data-testid="c360-all-activity" onClick={()=>go('activity')}>{L('history')}</Button></div><ActivityList rows={activity.slice(0,8)}/></>}</>}
 {active==='workshop'&&<>
  <div className="c360-section-top"><h2>{L('workshop')}</h2>
   {tabs.includes('settings')&&<Button variant="secondary small" onClick={()=>go('settings')}>{language==='el'?'Ρυθμίσεις πύλης':'Portal settings'}</Button>}
   <Button variant="secondary small" onClick={()=>go('business')}>{L('business')}</Button>
  </div>
  <p>{language==='el'?'Ενεργοποιήστε την πύλη στις Ρυθμίσεις. Ελέγξτε τα δικαιώματα της επαφής παρακάτω.':'Enable the portal in Settings. Edit the contact below to choose what they can see, including Customer read. This grants access to this customer only. Staff and dealer access are separate.'}</p>
  <details><summary>{language==='el'?'Επαγγελματικός λογαριασμός και έγκριση':'Business account and workshop approval'}</summary>
   <BusinessApprovalPanel key={c.id+':'+version} customer={c} onSaved={refresh}/>
  </details>
  <CustomerInvitePanel key={cid+':'+version} cid={cid!} customer={c} onAddContact={can('customer.write')?()=>onEdit('contacts'):undefined}/>
  <RecordsPanel cid={cid!} kind="contacts" version={version} canWrite={can('customer.write')} onEdit={onEdit} refresh={refresh}/>
 </>}
 {active==='business'&&<><div className="c360-section-top"><h2>{L('business')}</h2>{can('customer.write')&&<Button variant="secondary small" data-testid="c360-edit-business" onClick={()=>setEdit(true)}><Pencil size={15}/>{L('edit')}</Button>}</div><dl className="c360-business-grid">{['legal_name','name','email','phone','secondary_phone','vat_number','tax_identification','country_code','region','city','postal_code','address','billing_address','shipping_address','website','internal_reference','internal_description'].map(k=><div key={k}><dt>{L(k)}</dt><dd data-testid={`c360-business-${k}`}>{c[k]||'—'}</dd></div>)}</dl>{can('customer.settings.write')&&<BusinessApprovalPanel key={c.id+':'+version} customer={c} onSaved={refresh}/>}<RecordsPanel cid={cid!} kind="contacts" version={version} canWrite={can('customer.write')} onEdit={onEdit} refresh={refresh}/>{can('customer.settings.write')&&<CustomerInvitePanel key={cid+':'+version} cid={cid!} customer={c} onAddContact={can('customer.write')?()=>onEdit('contacts'):undefined}/>}</>}
 {active==='tools'&&can('tools.write')&&params.get('registration')&&
  <RegistrationCheck key={cid+':'+params.get('registration')} cid={cid!} ticket={params.get('registration')!} options={options} refresh={refresh}/>}
 {['tools','vehicles','notes'].includes(active)&&<RecordsPanel cid={cid!} kind={active} version={version} canWrite={can(active==='notes'?'customer.notes.write':'tools.write')} onEdit={onEdit} refresh={refresh} options={options} onAssign={active==='tools'&&can('licenses.write')?tool=>goLicenses('updates',tool.id):undefined}/>}
 {active==='licenses'&&<section className="c360-licence-hub" data-testid="c360-licence-hub">
 <div className="c360-section-top"><div><h2>{L('licenses')}</h2><p className="c360-muted">{language==='el'?'Όλες οι άδειες του πελάτη διαχειρίζονται εδώ. Κάθε τύπος έχει διαφορετικό σκοπό και ημερομηνία λήξης.':'Manage this customer’s licences in one place. Each coverage type has its own expiry and actions.'}</p></div></div>
 <div className="c360-licence-guide">
  {licenseKinds.map(kind=><button type="button" key={kind} className={licenseTab===kind?'is-active':''}
   data-testid={`c360-license-tab-${kind}`} aria-pressed={licenseTab===kind}
   onClick={()=>goLicenses(kind,toolFilter)}><strong>{L(kind)}</strong>
   <span>{licenseDescription[kind][language==='el'?'el':'en']}</span></button>)}
 </div>
 <div className="c360-licence-toolbar">
  <label htmlFor="c360-licence-tool-filter">{language==='el'?'Εργαλείο':'Purchased tool'}</label>
  <select id="c360-licence-tool-filter" data-testid="c360-licence-tool-filter" value={toolFilter}
   onChange={e=>goLicenses(licenseTab,e.target.value)}>
   <option value="">{language==='el'?'Όλα τα εργαλεία και οι γενικές άδειες':'All tools and customer-wide licences'}</option>
   {(options.tools||[]).map((tool:any)=><option key={tool.id} value={tool.id}>{tool.name} · {tool.serial_number||tool.id}</option>)}
   {toolFilter&&!(options.tools||[]).some((tool:any)=>tool.id===toolFilter)&&<option value={toolFilter}>{language==='el'?'Το επιλεγμένο εργαλείο δεν είναι διαθέσιμο':'Selected tool not available'}</option>}
  </select>
  {toolFilter&&<button className="c360-filter-reset" type="button" data-testid="c360-clear-licence-tool-filter" onClick={()=>goLicenses(licenseTab)}>{language==='el'?'Καθαρισμός':'Clear filter'}</button>}
 </div>
 <RecordsPanel key={licenseTab} cid={cid!} kind={licenseTab} version={version} canWrite={can('licenses.write')}
  onEdit={onEdit} refresh={refresh} options={options} toolFilter={toolFilter}/>
 </section>}
 {['support','remote','files'].includes(active)&&<LinkedPanel key={active} cid={cid!} domain={active} version={version} options={options} refresh={refresh}/>}
 {active==='communications'&&<CommunicationsPanel cid={cid!} version={version} options={options} refresh={refresh}/>}
 {active==='accounting'&&<FinancePanel key={cid} cid={cid!} version={version} refresh={refresh}/>}
 {active==='loyalty'&&<LoyaltyPoints customerId={cid!} staffView/>}
 {active==='documents'&&<DocumentsPanel cid={cid!} version={version} refresh={refresh} canWrite={can('customer.documents.write')} vehicles={options.vehicles||[]}/>}
 {active==='consent'&&<ConsentPanel cid={cid!} version={version} options={options} refresh={refresh} canWrite={can('customer.consent.write')}/>}
 {active==='settings'&&<SettingsPanel cid={cid!} customer={c} options={options} refresh={refresh} version={version} canWrite={can('customer.settings.write')}/>}
 {active==='activity'&&<><h2>{L('activity')}</h2><ActivityList rows={activity}/>{activity.length>=100&&<Button variant="secondary" data-testid="c360-more-activity" onClick={()=>api(`/customers/${cid}/360/activity?skip=${activity.length}`).then(r=>setActivity([...activity,...r])).catch(setError)}>{L('load_more')}</Button>}</>}
 </main></div>
 {edit&&<CustomerForm open initial={c} onClose={()=>setEdit(false)} onSaved={refresh}/>}
 {editor&&<RecordForm cid={cid!} kind={editor.kind} initial={editor.initial} options={{...options,...(active==='licenses'&&toolFilter?{selectedTool:toolFilter}:{})}} onClose={()=>{setEditor(null);setOptions({...options,selectedTool:null});}} onSaved={refresh}/>}
 </div>;
}

export const ActivityList=({rows}:{rows:any[]})=>{const{language}=useApp();return <div className="c360-timeline">{rows.length?rows.map(r=><div data-testid={`c360-activity-${r.id}`} key={r.id}><span className="c360-event-dot"/><div><strong>{r.action.replaceAll('.',' · ').replaceAll('_',' ')}</strong><small>{r.actor_name} · {r.entity_type} · {r.entity_id?.slice(0,8)}</small></div><time>{new Date(r.created_at).toLocaleString(language==='el'?'el-GR':'en-GB')}</time></div>):<p data-testid="c360-activity-empty">{cLabel('no_records',language)}</p>}</div>;};

function RegistrationCheck({cid,ticket,options,refresh}:any){
 const {language,error}=useApp(),el=language==='el';
 const [device,setDevice]=useState<any>(),[open,setOpen]=useState(false),[saved,setSaved]=useState(false);
 if(saved)return <p role="status">{el?'Η συσκευή καταχωρίστηκε.':'Device registered.'}</p>;
 return <section className="c360-record">
  {!device?<Button type="button" onClick={async()=>{
   try{
    const item=await api('/support/tickets/'+encodeURIComponent(ticket)+'/registration');
    if(item.customer_id!==cid)throw Error(el?'Λάθος πελάτης':'Account mismatch');
    setDevice(item);
   }catch(e){error(e);}
  }}>{el?'Έλεγχος αιτήματος και σειριακού':'Review request and serial'}</Button>:<>
   <p>{device.brand} · {device.name} · {device.serial_number}</p>
   {device.possible_duplicate?<p role="alert">{el?'Πιθανή διπλή εγγραφή. Ελέγξτε την ιδιοκτησία.':'Possible duplicate. Check ownership before proceeding.'}</p>:
    <Button type="button" onClick={()=>setOpen(true)}>{el?'Επιβεβαίωσα την ιδιοκτησία · Άνοιγμα φόρμας':'Ownership verified · Open device form'}</Button>}
   {open&&<RecordForm kind="tools" cid={cid} initial={null} options={{...options,registration:device}} onClose={()=>setOpen(false)} onSaved={()=>{setSaved(true);refresh();}}/>}
  </>}
 </section>;
}
