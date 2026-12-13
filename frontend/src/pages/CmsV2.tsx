import EuroInput from '../components/EuroInput';
import RevisionCompare from '../components/RevisionCompare';
import {useDraftRecovery} from '../components/useDraftRecovery';
import {useEditConfirmation} from '../components/EditConfirmation';
import React,{useState,useRef} from 'react';
import {Link} from 'react-router-dom';
import {Plus,ArrowUpRight,Save,Eye,FileText,ChevronUp,ChevronDown,Trash2,History,Check,Send,ImagePlus,Copy,Search,Settings2,Layers,ShieldCheck,GripVertical} from 'lucide-react';
import {toast} from 'sonner';
import {useApp} from '../context';
import {api,uploadFile,uploadFileWithProgress} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Field,Modal,FormActions,Badge,Empty,SearchInput,Notice,DateText} from '../components/Elements';
import {StructuredFields,LocaleField} from '../components/CmsFields';
import CmsImagePicker from '../components/CmsImagePicker';
import EventAutomationEditor from '../components/EventAutomationEditor';
import '../cms-v2.css';
import '../cms-page-sections.css';
import {PresentationPanel} from '../components/shop/PresentationPanel';
import PartnerLocationsAdmin from '../components/PartnerLocationsAdmin';
import {ContentBlocksEditor,ContentBlocksPreview} from '../components/CmsContentBlocks';
import {SERVICE_CATEGORY_ICON_OPTIONS,serviceCategoryEditorDefaults} from '../service-categories';
import CmsVisualCanvas from '../components/CmsVisualCanvas';
import CmsDesignStudio from '../components/CmsDesignStudio';
import {moveCmsById,moveCmsItem} from '../cms-drag';
import EventLocationScheduleEditor from '../components/EventLocationScheduleEditor';
import {LocationBlock,scheduleBlocksFromSessions,scheduleSlots,nicosiaLocalDateTime,nicosiaLocalToUtc} from '../event-location-schedule';

const KINDS=['pages','training','events','categories','blog_posts','blog_categories'];
const SERVICE_CATEGORY_TAB='service_categories';
const STATIC_PAGES=[
 {id:'services',path:'/services',en:'Services overview',el:'Επισκόπηση υπηρεσιών'},
 {id:'service-cars',path:'/services?category=cars',en:'Cars',el:'Αυτοκίνητα'},
 {id:'service-marine',path:'/services?category=marine',en:'Marine',el:'Θαλάσσια'},
 {id:'service-motorcycles',path:'/services?category=motorcycles',en:'Motorcycles',el:'Μοτοσικλέτες'},
 {id:'service-trucks',path:'/services?category=trucks',en:'Trucks',el:'Φορτηγά'},
 {id:'service-agricultural',path:'/services?category=agricultural',en:'Agricultural',el:'Γεωργικά'},
 {id:'service-ecu-file-service',path:'/services/ecu-file-service',en:'ECU file services',el:'Υπηρεσίες αρχείων ECU'},
 {id:'service-remote-technician-support',path:'/services/remote-technician-support',en:'Remote technician support',el:'Απομακρυσμένη τεχνική υποστήριξη'},
 {id:'service-tools-software',path:'/services/tools-software',en:'Tools and software',el:'Εργαλεία και λογισμικό'},
 {id:'support',path:'/support',en:'Technical support',el:'Τεχνική υποστήριξη'},
 {id:'company',path:'/company',en:'About RTEQ',el:'Σχετικά με την RTEQ'},
 {id:'contact',path:'/contact',en:'Contact',el:'Επικοινωνία'},
 {id:'privacy-policy',path:'/privacy-policy',en:'Privacy policy',el:'Πολιτική απορρήτου'},
 {id:'terms-and-conditions',path:'/terms-and-conditions',en:'Terms and conditions',el:'Όροι και προϋποθέσεις'},
 {id:'refund-returns',path:'/refund-returns',en:'Refunds and returns',el:'Επιστροφές χρημάτων και προϊόντων'},
 {id:'rights-reserved',path:'/rights-reserved',en:'All rights reserved',el:'Με επιφύλαξη παντός δικαιώματος'},
];
const entryBase=(kind:string)=>kind==='blog_posts'?'blog':kind==='blog_categories'?'blog/category':kind==='articles'?'knowledge':kind==='categories'?'knowledge/category':kind;
const makeEntry=()=>({title:{en:'',el:''},slug:'',description:{en:'',el:''},body:{en:'',el:''},sections:[],image:'',event_gallery:[],alt:{en:'',el:''},seo_title:{en:'',el:''},seo_description:{en:'',el:''},noindex:false,category:'',category_id:null,source_url:'',price_minor:0,sku:'',brand:'',purchase_mode:'enquiry',order:0,tags:[],event_starts_at:'',event_ends_at:'',venue:{en:'',el:''},event_organizer:{en:'',el:''},registration_url:'',event_status:'scheduled',event_sessions:[],revision:1});
const payload=(row:any)=>Object.fromEntries(Object.keys(makeEntry()).map(k=>[k,row[k]??(makeEntry() as any)[k]]));

export default function CmsV2(){
 const{t,local,error,user,refreshConfig,language}=useApp();const[tab,setTab]=useState(()=>new URLSearchParams(window.location.search).get('tab')==='review_queue'?'review_queue':'layout'),[draft,setDraft]=useState<any>(null),[entries,setEntries]=useState<any[]>([]),[editing,setEditing]=useState<any>(null),[search,setSearch]=useState(''),[busy,setBusy]=useState(false),[sectionId,setSectionId]=useState('hero'),[staticPageId,setStaticPageId]=useState('services'),[reviewAction,setReviewAction]=useState<'submit'|'publish'|null>(null),[reason,setReason]=useState('');
 const canPublish=user.permissions.includes('cms.publish');
 const edit=useEditConfirmation();
 const savedData=useRef<any>(null);
 const changed=!!draft&&draft.data!==savedData.current;
 const [siteHistory,setSiteHistory]=useState<any[]|null>(null);
 const siteCopy=useDraftRecovery('site',draft?'site':'',draft?.revision,draft?.data,changed,
  data=>setDraft({...draft,data}));
 const acceptSite=(value:any)=>{savedData.current=value.data;setDraft(value);};
 const sectionDragged=useRef<string|null>(null);
 const loadSite=()=>api('/cms/site').then(acceptSite).catch(error);
 const loadEntries=()=>api('/cms/entries/'+tab).then(setEntries).catch(error);
 useResourceEffect(()=>{loadSite();},[]);
 useResourceEffect(()=>{if(KINDS.includes(tab))loadEntries();setSearch('');},[tab]);
 const saveSite=async()=>{
  if(busy||!await edit.ask('draft',language==='el'?'Ιστότοπος':'Website',draft.revision))return;
  setBusy(true);
  try{
   const result=await api('/cms/site','PUT',{revision:draft.revision,data:draft.data});
   siteCopy.clear();
   savedData.current=result.data;
   setDraft((current:any)=>current.data===draft.data?result:{...result,data:current.data});
   toast.success(t('save_draft'));
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const reviewSite=async(operation:'submit'|'publish')=>{
  if(busy||changed)return;
  if(edit.quick&&!await edit.ask(operation,language==='el'?'Ιστότοπος':'Website',draft.revision))return;
  setBusy(true);
  try{
   const result=await api('/cms/site/review','POST',{action:operation,revision:draft.revision,
    reason:edit.note(reason,operation,'website',draft.revision)});
   savedData.current=result.data;
   setDraft((current:any)=>current.data===draft.data?result:{...result,data:current.data});
   setReviewAction(null);
   toast.success(t('saved'));
   if(operation==='publish')await refreshConfig();
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const beginSite=(operation:'submit'|'publish')=>{
  if(edit.quick){void reviewSite(operation);return;}
  setReviewAction(operation);setReason('');
 };
 const change=(key:string,value:any)=>setDraft({...draft,data:{...draft.data,[key]:value}});
 const changeComposition=(key:string,value:any)=>change('composition',{...draft.data.composition,[key]:value});
 const sections=draft?.data.composition.sections||[];const selected=sections.find((s:any)=>s.id===sectionId);
 const tabs=['layout','design','shop_presentation',...KINDS,SERVICE_CATEGORY_TAB,'partner_centres','navigation','media','seo','translations','review_queue'];
 return <><PageHeading title={t('cms')} subtitle={t('cms_subtitle')} action={<Link to="/" className="btn secondary" data-testid="cms-view-website">{t('preview')}<ArrowUpRight size={16}/></Link>}/><div className="cms-console"><nav className="cms-local-nav" aria-label={t('cms')}>{tabs.map(x=><button key={x} className={tab===x?'active':''} data-testid={`cms-tab-${x}`} onClick={()=>setTab(x)}>{x==='layout'?<Layers size={16}/>:x==='review_queue'?<ShieldCheck size={16}/>:<FileText size={15}/>}<span>{x===SERVICE_CATEGORY_TAB?(language==='el'?'Κατηγορίες υπηρεσιών':'Service categories'):x==='design'?(language==='el'?'Σχεδίαση & γραμματοσειρές':'Design & typography'):t(x)}</span></button>)}<Link className="cms-knowledge-link" data-testid="cms-unified-knowledge" to="/workspace/knowledge"><FileText size={15}/>{t('knowledge')}<ArrowUpRight size={14}/></Link></nav><div className="cms-workbench">
  {['layout','design','pages',SERVICE_CATEGORY_TAB,'events','training','partner_centres','navigation','seo','translations'].includes(tab)&&draft&&<>{siteCopy.notice}<div className="cms-savebar"><div><Badge value={draft.workflow}/><span data-testid="site-revision">v{draft.revision}</span>{changed&&<small role="status">{language==='el'?'Αποθηκεύστε τις αλλαγές πριν τον έλεγχο':'Save your changes before review'}</small>}</div><div><Button variant="secondary small" data-testid="site-history" onClick={()=>api('/editor/site-history').then(setSiteHistory).catch(error)}><History size={15}/>{t('history')}</Button><Button variant="secondary small" data-testid="cms-save-draft" disabled={busy} onClick={saveSite}><Save size={15}/>{t('save_draft')}</Button><Button variant="secondary small" data-testid="cms-submit-site-review" disabled={draft.workflow==='published'||draft.workflow==='in_review'||busy||changed} onClick={()=>beginSite('submit')}><Send size={14}/>{t('submit_review')}</Button>{canPublish&&draft.workflow==='in_review'&&<Button variant="small" data-testid="cms-publish-site" disabled={busy||changed} onClick={()=>beginSite('publish')}><Check size={15}/>{t('approve_publish')}</Button>}</div></div>
 {tab==='design'&&<CmsDesignStudio value={draft.data.composition?.theme} onChange={value=>changeComposition('theme',value)} language={language}/>}
 {tab==='layout'&&<><CmsVisualCanvas sections={sections} selectedId={sectionId} onSelect={setSectionId} language={language} theme={draft.data.composition?.theme} onChange={next=>changeComposition('sections',next)}/><div className="layout-builder"><aside className="section-outline"><h2>{t('layout')}</h2>{sections.map((s:any,i:number)=><div key={s.id} className={sectionId===s.id?'selected':''} draggable
 onDragStart={event=>{sectionDragged.current=s.id;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',s.id);}}
 onDragOver={event=>{if(sectionDragged.current)event.preventDefault();}}
 onDrop={event=>{event.preventDefault();const from=sectionDragged.current;sectionDragged.current=null;if(from)changeComposition('sections',moveCmsById(sections,from,s.id));}}
 onDragEnd={()=>{sectionDragged.current=null;}}
 title={language==='el'?'Σύρετε για αλλαγή σειράς':'Drag to reorder sections'}
 data-testid={`cms-outline-draggable-${s.id}`}><button className="section-select" data-testid={`cms-section-${s.id}`} onClick={()=>setSectionId(s.id)}><span>{String(i+1).padStart(2,'0')}</span>{s.kind}</button><input type="checkbox" data-testid={`section-enabled-${s.id}`} aria-label={t('visible')} checked={s.enabled} onChange={e=>changeComposition('sections',sections.map((x:any)=>x.id===s.id?{...x,enabled:e.target.checked}:x))}/><div>{[-1,1].map(d=><button key={d} data-testid={`section-${s.id}-${d===-1?'up':'down'}`} aria-label={t(d===-1?'move_up':'move_down')} disabled={i+d<0||i+d>=sections.length} onClick={()=>{const next=[...sections];[next[i],next[i+d]]=[next[i+d],next[i]];changeComposition('sections',next);}}>{d===-1?<ChevronUp size={13}/>:<ChevronDown size={13}/>}</button>)}</div></div>)}<Button variant="secondary small" data-testid="cms-add-section" onClick={()=>{const id='section-'+Date.now();changeComposition('sections',[...sections,{id,kind:'text',enabled:true,title:{en:'',el:''},description:{en:'',el:''},button:{en:'',el:''},link:'/contact'}]);setSectionId(id);}}><Plus size={15}/>{t('create')}</Button></aside><section className="section-properties">{selected&&<><div className="property-heading"><h2>{selected.kind}</h2><button data-testid="cms-remove-section" aria-label={t('delete')} onClick={()=>{changeComposition('sections',sections.filter((s:any)=>s.id!==selected.id));setSectionId(sections.find((s:any)=>s.id!==selected.id)?.id||'');}}><Trash2 size={16}/></button></div>{selected.image&&<img className="section-image-preview" src={selected.image} alt={local(selected.alt)||selected.kind}/>}<StructuredFields value={selected} path={'section.'+selected.id} onChange={v=>changeComposition('sections',sections.map((x:any)=>x.id===selected.id?v:x))}/></>}</section></div><details className="cms-settings-group"><summary>{t('branding')}</summary><StructuredFields value={draft.data.brand} path="brand" onChange={v=>change('brand',v)}/></details><details className="cms-settings-group"><summary>Footer & social links / Υποσέλιδο</summary><StructuredFields value={draft.data.composition.footer} path="footer" onChange={v=>changeComposition('footer',v)}/></details><details className="cms-settings-group"><summary>{t('contact_details')}</summary><StructuredFields value={draft.data.composition.contact} path="contact" onChange={v=>changeComposition('contact',v)}/></details><details className="cms-settings-group"><summary>{t('company')} · {t('body')}</summary><StructuredFields value={draft.data.content} path="content" onChange={v=>change('content',v)}/></details></>}
 {tab==='navigation'&&<MenuEditor data={draft.data} onChange={data=>setDraft({...draft,data})}/>}
  {tab===SERVICE_CATEGORY_TAB&&draft&&<><ServiceSectionsOrder value={draft.data.composition?.services_layout} onChange={next=>changeComposition('services_layout',next)} language={language}/><ServiceCategoriesEditor categories={draft.data.categories||[]} language={language} onChange={categories=>change('categories',categories)}/></>}
 {tab==='translations'&&<><SearchInput value={search} onChange={setSearch} placeholder={t('search')}/><div className="translation-table"><div className="translation-table-header"><span>{t('key')}</span><span>EN</span><span>ΕΛ</span></div>{Object.keys(draft.data.labels.en).filter(k=>(k+draft.data.labels.en[k]+draft.data.labels.el[k]).toLowerCase().includes(search.toLowerCase())).map(k=><div key={k}><code>{k}</code>{['en','el'].map(l=><input key={l} data-testid={`translation-${k.replaceAll('.','-')}-${l}`} value={draft.data.labels[l][k]||''} onChange={e=>change('labels',{...draft.data.labels,[l]:{...draft.data.labels[l],[k]:e.target.value}})}/>)}</div>)}</div></>}
 {tab==='seo'&&<><section className="cms-settings-group"><h2>Search visibility & metadata / SEO</h2><StructuredFields value={draft.data.composition.seo} path="seo" onChange={v=>changeComposition('seo',v)}/><div className="seo-resource-links"><a data-testid="cms-sitemap-link" href="/sitemap.xml" target="_blank" rel="noreferrer">sitemap.xml<ArrowUpRight size={14}/></a><a data-testid="cms-robots-link" href="/robots.txt" target="_blank" rel="noreferrer">robots.txt<ArrowUpRight size={14}/></a></div></section><RedirectManager/></>}
 </>}
 {KINDS.includes(tab)&&<>{tab==='pages'&&draft&&<StaticPagesEditor pages={STATIC_PAGES} selectedId={staticPageId} onSelect={setStaticPageId} value={draft.data.composition.static_pages?.[staticPageId]||{title:{en:'',el:''},description:{en:'',el:''},sections:[],contact_methods:[]}} onChange={value=>changeComposition('static_pages',{...draft.data.composition.static_pages,[staticPageId]:value})} language={language} local={local}/>}{(tab==='events'||tab==='training')&&draft&&<CmsModuleLandingEditor moduleKey={tab} value={draft.data.composition.module_pages?.[tab]||{title:{en:'',el:''},description:{en:'',el:''},sections:[]}} onChange={value=>changeComposition('module_pages',{...draft.data.composition.module_pages,[tab]:value})} language={language}/>}<div className="content-list-heading"><div><h2>{tab==='events'?(language==='el'?'Εκδηλώσεις':'Events'):t(tab)}</h2><span>{entries.length} records</span></div><Button data-testid={`cms-add-${tab}`} variant="small" onClick={()=>setEditing(makeEntry())}><Plus size={16}/>{t('create')}</Button></div><SearchInput value={search} onChange={setSearch} placeholder={t('search')}/>{entries.length?<div className="content-entry-list">{entries.filter(r=>(local(r.title)+r.slug).toLowerCase().includes(search.toLowerCase())).map(r=><button data-testid={`cms-entry-${r.id}`} key={r.id} onClick={()=>setEditing(r)}>{r.image?<img src={r.image} alt=""/>:<div className="entry-image-empty"><FileText size={21}/></div>}<span><strong>{local(r.title)||r.slug}</strong><small>/{entryBase(tab)}/{r.slug} · v{r.revision}{tab==='events'&&r.event_starts_at?` · ${new Date(r.event_starts_at).toLocaleString(language==='el'?'el-GR':'en-IE')}`:''}</small></span><Badge value={r.workflow}/><ArrowUpRight size={16}/></button>)}</div>:<Empty/>}</>}
  {tab==='partner_centres'&&<>{draft&&<CmsModuleLandingEditor moduleKey="partner_centres" value={draft.data.composition.module_pages?.partner_centres||{title:{en:'',el:''},description:{en:'',el:''},sections:[]}} onChange={value=>changeComposition('module_pages',{...draft.data.composition.module_pages,partner_centres:value})} language={language}/>}<PartnerLocationsAdmin/></>}
 {tab==='media'&&<MediaManager/>}{tab==='review_queue'&&<ReviewQueue onOpen={(kind,row)=>{setTab(kind);setEditing(row);}}/>}
 {tab==='shop_presentation'&&<PresentationPanel/>}
 </div></div>{editing&&<EntryEditor kind={tab} initial={editing} onClose={()=>setEditing(null)} onSaved={loadEntries}/>}
 {edit.dialog}
 {siteHistory&&<Modal open title={language==='el'?'Ιστορικό δημοσιεύσεων':'Website publication history'} onClose={()=>setSiteHistory(null)}>
  {siteHistory.length?<RevisionCompare history={siteHistory} current={{...draft.data,revision:draft.revision}}/>:<Empty/>}
 </Modal>}
 <Modal open={!!reviewAction} onClose={()=>{if(!busy)setReviewAction(null);}} title={t(reviewAction==='publish'?'approve_publish':'submit_review')}>
  <form onSubmit={e=>{e.preventDefault();if(reviewAction)void reviewSite(reviewAction);}}>
   <Field label={t('reason')}><textarea data-testid="site-review-reason" required minLength={3} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
   <FormActions busy={busy} onClose={()=>setReviewAction(null)}/>
  </form>
 </Modal></>;
}

function CmsModuleLandingEditor({moduleKey,value,onChange,language}:{moduleKey:'events'|'training'|'partner_centres';value:any;onChange:(value:any)=>void;language:string}){
 const el=language==='el';
 const labels:any={events:el?'Εκδηλώσεις':'Events',training:el?'Εκπαίδευση':'Training',partner_centres:el?'Κανάλι συνεργατών':'Partner network'};
 const update=(key:string,next:any)=>onChange({...value,[key]:next});
 return <section className="cms-static-page-editor" data-testid={`cms-module-landing-${moduleKey}`}><header><div><span className="ref-eyebrow">{el?'ΕΠΕΞΕΡΓΑΣΙΑ ΑΥΤΟΝΟΜΗΣ ΣΕΛΙΔΑΣ':'EDIT STANDALONE PAGE'}</span><h2>{labels[moduleKey]}</h2></div></header><p className="cms-static-page-help">{el?'Αυτές οι ρυθμίσεις αφορούν μόνο την αυτόνομη σελίδα και δημοσιεύονται μέσω της κοινής διαδικασίας ελέγχου του ιστότοπου.':'These settings apply to this standalone page and use the site review and publish workflow. Records and locations remain managed below in this dedicated CMS area.'}</p><LocaleField label={el?'Τίτλος σελίδας':'Page title'} value={value.title||{}} onChange={next=>update('title',next)} id={`module-page-title-${moduleKey}`}/><LocaleField label={el?'Εισαγωγικό κείμενο':'Introduction'} value={value.description||{}} onChange={next=>update('description',next)} id={`module-page-description-${moduleKey}`} multiline/><CmsImagePicker label={el?'Εικόνα κύριας ενότητας · URL':'Hero image · URL'} id={`module-page-image-${moduleKey}`} value={value.hero_image||''} onChange={next=>update('hero_image',next)}/><LocaleField label={el?'Εναλλακτικό κείμενο εικόνας':'Image alt text'} value={value.hero_image_alt||{}} onChange={next=>update('hero_image_alt',next)} id={`module-page-image-alt-${moduleKey}`}/><ContentBlocksEditor sections={value.sections||[]} onChange={next=>update('sections',next)} language={language}/><section className="cms-page-live-preview"><header><h3>{el?'Ζωντανή προεπισκόπηση':'Live page preview'}</h3><a href={`${el?'/el':''}/${moduleKey==='partner_centres'?'partner-centres':moduleKey}`} target="_blank" rel="noreferrer">{el?'Άνοιγμα σε νέα καρτέλα':'Open in new tab'}<ArrowUpRight size={13}/></a></header><iframe title={`${labels[moduleKey]} preview`} src={`${el?'/el':''}/${moduleKey==='partner_centres'?'partner-centres':moduleKey}`} loading="lazy"/></section></section>;
}

function ServiceSectionsOrder({value,onChange,language}:{value:any;onChange:(value:string[])=>void;language:string}){
 const el=language==='el',dragged=useRef<string|null>(null);
 const keys=Array.isArray(value)&&value.length===2&&value.includes('capabilities')&&value.includes('categories')?value:['capabilities','categories'];
 const names:any={capabilities:el?'Υπηρεσίες RTEQ':'RTEQ Services',categories:el?'Ανά τύπο οχήματος':'By vehicle type'};
 const reorder=(from:string,to:string)=>{if(from===to)return;onChange(moveCmsById(keys.map((id:string)=>({id})),from,to).map(item=>item.id));};
 return <section className="cms-service-sections-order" data-testid="cms-services-order">
 <h2>{el?'Σειρά ενοτήτων στη σελίδα Υπηρεσιών':'Services page section order'}</h2>
 <p>{el?'Σύρετε τις ενότητες για αλλαγή σειράς. Οι αλλαγές χρειάζονται έγκριση.':'Drag the public Services sections into position. Changes require publication approval.'}</p>
 <div className="cms-service-layout-list">{keys.map((id:string,i:number)=><div key={id} data-testid={`cms-service-layout-${id}`}
 onDragOver={e=>{if(dragged.current)e.preventDefault();}}
 onDrop={e=>{e.preventDefault();const from=dragged.current;dragged.current=null;if(from)reorder(from,id);}}>
 <span draggable className="cms-blocks-drag-handle"
 onDragStart={e=>{dragged.current=id;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',id);}}
 onDragEnd={()=>{dragged.current=null;}}><GripVertical size={17}/>{i+1}. {names[id]}</span>
 <button type="button" aria-label={el?'Μετακίνηση πάνω':'Move up'} disabled={i===0} onClick={()=>onChange(moveCmsItem(keys,i,i-1))}><ChevronUp size={17}/></button>
 <button type="button" aria-label={el?'Μετακίνηση κάτω':'Move down'} disabled={i===1} onClick={()=>onChange(moveCmsItem(keys,i,i+1))}><ChevronDown size={17}/></button>
 </div>)}</div></section>;
}

function ServiceCategoriesEditor({categories,onChange,language}:{categories:any[];onChange:(value:any[])=>void;language:string}){
 const el=language==='el';
 const rows=categories.map(serviceCategoryEditorDefaults);
 const draggedCategory=useRef<number|null>(null);
 const patch=(index:number,key:string,value:any)=>onChange(rows.map((row:any,i:number)=>i===index?{...row,[key]:value}:row));
 const add=()=>{
  let suffix=1,id='vehicle-area';
  while(rows.some((row:any)=>row.id===id)){suffix+=1;id=`vehicle-area-${suffix}`;}
  onChange([...rows,{id,name:{en:'',el:''},summary:{en:'',el:''},details:[],image:'',icon:'car',enabled:false}]);
 };
 const copy=el?{title:'Κατηγορίες υπηρεσιών',intro:'Διαχειριστείτε τις κατηγορίες οχημάτων και τις δημόσιες σελίδες υπηρεσιών. Αυτές οι ρυθμίσεις περνούν από την κοινή διαδικασία αποθήκευσης και έγκρισης του ιστότοπου.',add:'Προσθήκη κατηγορίας',enabled:'Ορατή στον ιστότοπο',slug:'Αναγνωριστικό σελίδας',slugHelp:'Το αναγνωριστικό καθορίζει τη διεύθυνση /services/{id}.',name:'Όνομα κατηγορίας',summary:'Περιγραφή',details:'Σημεία υποστήριξης',detail:'Σημείο',image:'Εικόνα',icon:'Εικονίδιο',remove:'Αφαίρεση κατηγορίας',empty:'Δεν έχουν προστεθεί κατηγορίες.'}:{title:'Service categories',intro:'Manage vehicle categories and their public service pages. These changes use the site’s shared save and approval workflow.',add:'Add category',enabled:'Visible on the website',slug:'Page identifier',slugHelp:'The identifier sets the page URL: /services/{id}.',name:'Category name',summary:'Summary',details:'Support points',detail:'Support point',image:'Image URL',icon:'Icon',remove:'Remove category',empty:'No categories have been added.'};
 return <section className="cms-service-categories" data-testid="cms-service-categories"><header><div><h2>{copy.title}</h2><p>{copy.intro}</p></div><Button type="button" variant="secondary" data-testid="cms-service-category-add" disabled={rows.length>=50} onClick={add}><Plus size={15}/>{copy.add}</Button></header>
  {rows.length?rows.map((row:any,index:number)=><article className="cms-service-category-card" key={`${row.id}-${index}`} data-testid={`cms-service-category-${index}`}
 onDragOver={e=>{if(draggedCategory.current!==null)e.preventDefault();}}
 onDrop={e=>{if(draggedCategory.current===null)return;e.preventDefault();const from=draggedCategory.current;draggedCategory.current=null;onChange(moveCmsItem(rows,from,index));}}>
 <span draggable className="cms-blocks-drag-handle" title={el?'Σύρετε κατηγορία':'Drag vehicle category'}
 onDragStart={e=>{draggedCategory.current=index;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',row.id);}}
 onDragEnd={()=>{draggedCategory.current=null;}}><GripVertical size={17}/>{el?'Αλλαγή σειράς':'Drag to reorder'}</span><div className="cms-service-category-heading"><strong>{row.name.en||row.name.el||row.id}</strong><label className="checkbox-label"><input type="checkbox" data-testid={`service-category-enabled-${index}`} checked={row.enabled!==false} onChange={event=>patch(index,'enabled',event.target.checked)}/>{copy.enabled}</label><div className="cms-service-category-tools">{[-1,1].map(direction=><button type="button" key={direction} aria-label={el?(direction<0?'Μετακίνηση επάνω':'Μετακίνηση κάτω'):(direction<0?'Move up':'Move down')} disabled={index+direction<0||index+direction>=rows.length} onClick={()=>{const next=[...rows];[next[index],next[index+direction]]=[next[index+direction],next[index]];onChange(next);}}>{direction<0?<ChevronUp size={15}/>:<ChevronDown size={15}/>}</button>)}<button type="button" data-testid={`service-category-remove-${index}`} aria-label={copy.remove} onClick={()=>onChange(rows.filter((_:any,i:number)=>i!==index))}><Trash2 size={15}/></button></div></div>
   <div className="cms-service-category-grid"><Field label={copy.slug}><input data-testid={`service-category-id-${index}`} required maxLength={100} pattern="[a-z0-9][a-z0-9-]*" value={row.id} onChange={event=>patch(index,'id',event.target.value.toLowerCase().replace(/[^a-z0-9-]/g,'-').replace(/-+/g,'-'))}/><small>{copy.slugHelp}</small></Field><Field label={copy.icon}><select data-testid={`service-category-icon-${index}`} value={row.icon||'wrench'} onChange={event=>patch(index,'icon',event.target.value)}>{SERVICE_CATEGORY_ICON_OPTIONS.map(icon=><option key={icon} value={icon}>{icon}</option>)}</select></Field><CmsImagePicker label={copy.image} id={`service-category-image-${index}`} value={row.image||''} onChange={next=>patch(index,'image',next)}/></div>
   <LocaleField label={copy.name} value={row.name||{}} onChange={value=>patch(index,'name',value)} id={`service-category-name-${index}`}/>
   <LocaleField label={copy.summary} value={row.summary||{}} onChange={value=>patch(index,'summary',value)} id={`service-category-summary-${index}`} multiline/>
   <div className="cms-service-category-details"><div><strong>{copy.details}</strong><Button type="button" variant="secondary small" data-testid={`service-category-detail-add-${index}`} disabled={(row.details||[]).length>=12} onClick={()=>patch(index,'details',[...(row.details||[]),{en:'',el:''}])}><Plus size={13}/>{el?'Προσθήκη':'Add'}</Button></div>{(row.details||[]).map((detail:any,detailIndex:number)=><article key={detailIndex}><LocaleField label={`${copy.detail} ${detailIndex+1}`} value={detail} onChange={value=>patch(index,'details',row.details.map((x:any,i:number)=>i===detailIndex?value:x))} id={`service-category-detail-${index}-${detailIndex}`}/><button type="button" data-testid={`service-category-detail-remove-${index}-${detailIndex}`} aria-label={el?'Διαγραφή σημείου':'Remove point'} onClick={()=>patch(index,'details',row.details.filter((_:any,i:number)=>i!==detailIndex))}><Trash2 size={14}/></button></article>)}</div>
  </article>):<div className="cms-static-empty">{copy.empty}</div>}
 </section>;
}

function StaticPagesEditor({pages,selectedId,onSelect,value,onChange,language,local}:{pages:any[];selectedId:string;onSelect:(id:string)=>void;value:any;onChange:(value:any)=>void;language:string;local:(value:any)=>string}){
 const selected=pages.find(page=>page.id===selectedId)||pages[0];
 const update=(key:string,next:any)=>onChange({...value,[key]:next});
 return <div className="cms-static-pages" data-testid="cms-static-pages">
  <aside className="cms-static-page-list"><header><h2>{language==='el'?'Σελίδες ιστότοπου':'Website pages'}</h2><p>{language==='el'?'Διαχειριστείτε πρόσθετο περιεχόμενο για τις στατικές σελίδες.':'Add and manage content blocks for the public pages that are not database records.'}</p></header>{pages.map(page=><button type="button" key={page.id} data-testid={`cms-static-page-${page.id}`} className={page.id===selected.id?'active':''} onClick={()=>onSelect(page.id)}><strong>{page[language]}</strong><small>{page.path}</small></button>)}</aside>
  <section className="cms-static-page-editor" data-testid="cms-static-page-editor"><header><div><span className="ref-eyebrow">{language==='el'?'ΕΠΕΞΕΡΓΑΣΙΑ ΣΕΛΙΔΑΣ':'EDIT WEBSITE PAGE'}</span><h2>{selected[language]}</h2><a href={selected.path} target="_blank" rel="noreferrer">{selected.path}<ArrowUpRight size={13}/></a></div></header>
   <p className="cms-static-page-help">{language==='el'?'Η προεπισκόπηση δείχνει την ενεργή δομή και τις εικόνες της σελίδας. Οι αλλαγές τίτλου, εισαγωγής και εικόνας αντικαθιστούν το αντίστοιχο περιεχόμενο της σελίδας. Οι εκδηλώσεις, η εκπαίδευση και τα κέντρα συνεργατών παραμένουν στις δικές τους ενότητες CMS.':'The live preview shows the current page structure and images. Heading, introduction and image edits replace the matching page content. Events, training and partner centres stay in their dedicated CMS sections.'}</p>
   <LocaleField label={language==='el'?'Κύριος τίτλος σελίδας':'Main page heading'} value={value.title||{}} onChange={next=>update('title',next)} id={`static-page-title-${selected.id}`}/>
   <LocaleField label={language==='el'?'Εισαγωγή σελίδας':'Page introduction'} value={value.description||{}} onChange={next=>update('description',next)} id={`static-page-description-${selected.id}`} multiline/>
   <CmsImagePicker label={language==='el'?'Εικόνα κύριας ενότητας · URL':'Hero image · URL'} id={`static-page-image-${selected.id}`} value={value.hero_image||''} onChange={next=>update('hero_image',next)}/>
   <LocaleField label={language==='el'?'Εναλλακτικό κείμενο εικόνας':'Image alt text'} value={value.hero_image_alt||{}} onChange={next=>update('hero_image_alt',next)} id={`static-page-image-alt-${selected.id}`}/>
   <ContentBlocksEditor sections={value.sections||[]} onChange={next=>update('sections',next)} language={language}/>
   {selected.id==='contact'&&<ContactMethodsEditor methods={value.contact_methods||[]} onChange={next=>update('contact_methods',next)} language={language}/>}
   <section className="cms-page-live-preview" data-testid="cms-static-page-live-preview"><header><h3>{language==='el'?'Ζωντανή προεπισκόπηση':'Live page preview'}</h3><a href={`${language==='el'?'/el':''}${selected.path}`} target="_blank" rel="noreferrer">{language==='el'?'Άνοιγμα σε νέα καρτέλα':'Open in new tab'}<ArrowUpRight size={13}/></a></header><iframe title={`${selected[language]} preview`} src={`${language==='el'?'/el':''}${selected.path}`} loading="lazy"/></section>
  </section>
 </div>;
}

function ContactMethodsEditor({methods,onChange,language}:{methods:any[];onChange:(value:any[])=>void;language:string}){
 const el=language==='el';
 const add=()=>onChange([...methods,{kind:'phone',label:{en:'Phone',el:'Τηλέφωνο'},value:{en:'',el:''},details:{en:'',el:''},url:''}]);
 const patch=(index:number,key:string,value:any)=>onChange(methods.map((row:any,i:number)=>i===index?{...row,[key]:value}:row));
 return <section className="cms-contact-methods" data-testid="cms-contact-methods"><header><div><h3>{el?'Στοιχεία επικοινωνίας':'Contact information'}</h3><p>{el?'Προσθέστε όσα στοιχεία επικοινωνίας χρειάζεστε.':'Add as many contact options as you need: phone, address, email, links or your own labels.'}</p></div><Button type="button" variant="secondary small" data-testid="cms-add-contact-method" disabled={methods.length>=50} onClick={add}><Plus size={14}/>{el?'Προσθήκη στοιχείου':'Add contact detail'}</Button></header>
  {methods.map((row:any,index:number)=><article className="cms-contact-method" key={index} data-testid={`cms-contact-method-${index}`}><div className="cms-contact-method-top"><strong>{el?'Στοιχείο':'Contact detail'} {index+1}</strong><select aria-label={el?'Τύπος στοιχείου':'Contact detail type'} data-testid={`cms-contact-kind-${index}`} value={row.kind||'other'} onChange={event=>patch(index,'kind',event.target.value)}><option value="phone">{el?'Τηλέφωνο':'Phone'}</option><option value="email">Email</option><option value="address">{el?'Διεύθυνση':'Address'}</option><option value="link">{el?'Σύνδεσμος':'Link'}</option><option value="other">{el?'Άλλο':'Other'}</option></select><button type="button" aria-label={el?'Μετακίνηση επάνω':'Move up'} disabled={index===0} onClick={()=>{const next=[...methods];[next[index],next[index-1]]=[next[index-1],next[index]];onChange(next);}}><ChevronUp size={15}/></button><button type="button" aria-label={el?'Μετακίνηση κάτω':'Move down'} disabled={index===methods.length-1} onClick={()=>{const next=[...methods];[next[index],next[index+1]]=[next[index+1],next[index]];onChange(next);}}><ChevronDown size={15}/></button><button type="button" aria-label={el?'Διαγραφή':'Remove'} data-testid={`cms-contact-remove-${index}`} onClick={()=>onChange(methods.filter((_:any,i:number)=>i!==index))}><Trash2 size={15}/></button></div>
   <LocaleField label={el?'Ετικέτα':'Label'} value={row.label||{}} onChange={value=>patch(index,'label',value)} id={`cms-contact-label-${index}`}/>
   <LocaleField label={row.kind==='address'?(el?'Διεύθυνση':'Address'):(el?'Τιμή':'Value')} value={row.value||{}} onChange={value=>patch(index,'value',value)} id={`cms-contact-value-${index}`} multiline={row.kind==='address'}/>
   <LocaleField label={el?'Πρόσθετες πληροφορίες':'Additional information'} value={row.details||{}} onChange={value=>patch(index,'details',value)} id={`cms-contact-details-${index}`} multiline/>
   {row.kind==='link'&&<Field label={el?'Σύνδεσμος (διαδρομή ιστότοπου ή HTTPS)':'Link (site path or HTTPS URL)'}><input data-testid={`cms-contact-link-${index}`} value={row.url||''} onChange={event=>patch(index,'url',event.target.value)} placeholder="/partner-centres or https://…"/></Field>}
  </article>)}
  {!methods.length&&<div className="cms-static-empty">{el?'Δεν έχουν προστεθεί στοιχεία.':'No custom contact details yet. The public page will use the email, phone and address from the global contact settings until you add details here.'}</div>}
 </section>;
}

function EntryEditor({kind,initial,onClose,onSaved}:{kind:string;initial:any;onClose:()=>void;onSaved:()=>void}){
  const{t,local,error,user,language}=useApp();const[blogCategories,setBlogCategories]=useState<any[]>([]);const[row,setRow]=useState({...makeEntry(),...initial,sections:initial.sections||[],event_starts_at:nicosiaLocalDateTime(initial.event_starts_at||''),event_ends_at:nicosiaLocalDateTime(initial.event_ends_at||'')}),[tab,setTab]=useState('content'),[busy,setBusy]=useState(false),[history,setHistory]=useState<any[]>([]),[action,setAction]=useState<string|null>(null),[reason,setReason]=useState('');
 const edit=useEditConfirmation();
 const savedRow=useRef(row);
 const[locationBlocks,setLocationBlocks]=useState<LocationBlock[]>(()=>scheduleBlocksFromSessions(initial.event_sessions||[],()=>crypto.randomUUID()));
 const[locationsChanged,setLocationsChanged]=useState(false);
 const changed=row!==savedRow.current||locationsChanged;
 const entryCopy=useDraftRecovery(kind,row.id||'new',row.id?row.revision:0,
  {fields:payload(row),locationBlocks,locationsChanged},changed,value=>{
   setRow({...row,...payload(value.fields),revision:row.revision});
   if(kind==='events'){setLocationBlocks(value.locationBlocks);setLocationsChanged(value.locationsChanged);}
  });
 const acceptEntry=(value:any)=>{
  const next={...value,event_starts_at:nicosiaLocalDateTime(value.event_starts_at||''),event_ends_at:nicosiaLocalDateTime(value.event_ends_at||'')};
  savedRow.current=next;setRow(next);
  if(kind==='events'){setLocationBlocks(scheduleBlocksFromSessions(value.event_sessions||[],()=>crypto.randomUUID()));setLocationsChanged(false);}
 };
 const reviewEntry=async(operation:string)=>{
  if(changed||busy)return;
  if(edit.quick&&!await edit.ask(operation==='publish'?'publish':operation==='withdraw'?'withdraw':'submit',local(row.title)||t(kind),row.revision))return;
  setBusy(true);
  try{
   const result=await api('/cms/entries/'+kind+'/'+row.id+'/review','POST',{
    action:operation,revision:row.revision,reason:edit.note(reason,operation,kind,row.revision)});
   acceptEntry(result);setAction(null);onSaved();toast.success(t('saved'));
  }catch(e){error(e);}finally{setBusy(false);}
 };
 const beginEntry=(operation:string)=>{
  if(edit.quick){void reviewEntry(operation);return;}
  setAction(operation);setReason('');
 };
 const onLocationsChange=(next:LocationBlock[])=>{setLocationBlocks(next);setLocationsChanged(true);};
 const canPublish=user.permissions.includes('cms.publish');const update=(k:string,v:any)=>setRow({...row,[k]:v});
  const save=async()=>{
   if(busy||!await edit.ask('draft',local(row.title)||t(kind),row.id?row.revision:undefined))return;
   setBusy(true);try{
   const data=payload(row);
   if(kind==='events'){
    data.event_gallery=(row.event_gallery||[]).filter((v:string)=>v.trim());
    data.event_starts_at=row.event_starts_at?nicosiaLocalToUtc(row.event_starts_at).toISOString():'';
    data.event_ends_at=row.event_ends_at?nicosiaLocalToUtc(row.event_ends_at).toISOString():'';
    if(locationsChanged){
     const generated=scheduleSlots(locationBlocks);
     if(generated.errors.length)throw new Error(generated.errors.join(' '));
     data.event_sessions=generated.slots;
     if(generated.slots.length){
      const chronological=[...generated.slots].sort((a,b)=>Date.parse(a.starts_at)-Date.parse(b.starts_at));
      data.event_starts_at=chronological[0].starts_at;
      data.event_ends_at=chronological.reduce((max,slot)=>Date.parse(slot.ends_at||'')>Date.parse(max)?slot.ends_at!:max,chronological[0].ends_at||chronological[0].starts_at);
      data.venue=chronological[0].location;
     }
    }
   }
   const r=await api('/cms/entries/'+kind+(row.id?'/'+row.id:''),row.id?'PUT':'POST',data);
   entryCopy.clear();acceptEntry(r);setAction(null);
   onSaved();toast.success(t('save_draft'));
  }catch(e){error(e);}finally{setBusy(false);}};
 useResourceEffect(()=>{if(tab==='history'&&row.id)api(`/cms/entries/${kind}/${row.id}/history`).then(setHistory).catch(error);},[tab,row.id]);
 useResourceEffect(()=>{if(kind==='blog_posts')api('/cms/entries/blog_categories').then(setBlogCategories).catch(error);},[kind]);
  return <Modal open onClose={()=>{if(!busy)onClose();}} title={local(row.title)||t(kind)} description={`${t('cms')} · ${t('save_draft')}`}><fieldset disabled={busy} style={{display:'contents'}}>{entryCopy.notice}<div className="entry-editor-tabs">{['content','content_blocks',...(kind==='events'&&row.id?['registrations',...(user.permissions.includes('marketing.write')?['automations']:[])]:[]),'seo','preview','history'].map(x=><button key={x} data-testid={`entry-tab-${x}`} className={tab===x?'active':''} onClick={()=>setTab(x)}>{x==='content_blocks'?(language==='el'?'Τμήματα περιεχομένου':'Content blocks'):t(x)}</button>)}</div>
 {tab==='content'&&<><LocaleField label={t('title')} value={row.title} onChange={v=>update('title',v)} id="entry-title"/><Field label={t('slug')}><div className="slug-field"><span>/{entryBase(kind)}/</span><input data-testid="entry-slug" value={row.slug} onChange={e=>update('slug',e.target.value.toLowerCase().replace(/[^a-z0-9-]/g,'-'))}/></div></Field><LocaleField label={t('description')} value={row.description} onChange={v=>update('description',v)} id="entry-description" multiline/><LocaleField label={t('body')} value={row.body} onChange={v=>update('body',v)} id="entry-body" multiline/><CmsImagePicker label={t('image')} id="entry-image" value={row.image} onChange={next=>update('image',next)}/><LocaleField label="Image alt text / Περιγραφή εικόνας" value={row.alt} onChange={v=>update('alt',v)} id="entry-alt"/>{kind==='events'&&<section className="cms-settings-group" data-testid="entry-event-gallery"><h4>{language==='el'?'Φωτογραφίες εκδήλωσης':'Event photo gallery'}</h4><p>{language==='el'?'Προσθέστε έως 12 φωτογραφίες από τη βιβλιοθήκη ή ανεβάστε νέες. Η κύρια φωτογραφία βρίσκεται πιο πάνω.':'Add up to 12 photos from the media library or upload new photos. The main cover image is selected above.'}</p>{(row.event_gallery||[]).map((photo:string,i:number)=><div key={i} className="event-gallery-editor-item"><CmsImagePicker id={`entry-event-gallery-${i}`} label={`${language==='el'?'Φωτογραφία':'Photo'} ${i+1}`} value={photo} onChange={v=>update('event_gallery',row.event_gallery.map((x:string,j:number)=>j===i?v:x))}/><button type="button" onClick={()=>update('event_gallery',row.event_gallery.filter((_:string,j:number)=>j!==i))}>{language==='el'?'Αφαίρεση φωτογραφίας':'Remove photo'}</button></div>)}<button type="button" data-testid="entry-event-gallery-add" disabled={(row.event_gallery||[]).length>=12} onClick={()=>update('event_gallery',[...(row.event_gallery||[]),''])}>{language==='el'?'Προσθήκη φωτογραφίας':'Add photo'}</button></section>}<div className="form-grid">{kind==='blog_posts'?<Field label={t('blog_categories')}><select data-testid="entry-blog-category" value={row.category_id||''} onChange={e=>update('category_id',e.target.value||null)}><option value="">{t('none')}</option>{blogCategories.map((c:any)=><option key={c.id} value={c.id}>{local(c.title)} · {t('status.'+c.workflow)}</option>)}</select></Field>:<Field label={t('category')}><input data-testid="entry-category" value={row.category} onChange={e=>update('category',e.target.value)}/></Field>}<Field label={t('source')}><input data-testid="entry-source" value={row.source_url} onChange={e=>update('source_url',e.target.value)}/></Field><Field label="Order / Σειρά"><input data-testid="entry-order" type="number" min={0} value={row.order} onChange={e=>update('order',Number(e.target.value))}/></Field><Field label="Tags"><input data-testid="entry-tags" value={row.tags?.join(', ')||''} onChange={e=>update('tags',e.target.value.split(',').map(x=>x.trim()).filter(Boolean))}/></Field></div>{kind==='products'&&<div className="product-editor-fields"><h3>{t('shop')}</h3><div className="form-grid"><Field label={t('sku')}><input data-testid="entry-sku" value={row.sku} onChange={e=>update('sku',e.target.value)}/></Field><Field label={t('brand')}><input data-testid="entry-brand" value={row.brand} onChange={e=>update('brand',e.target.value)}/></Field><Field label={t('price')+' (€)'}><EuroInput data-testid="entry-price" value={row.price_minor} onMinor={digits=>update('price_minor',Number(digits))}/></Field><Field label="Purchase availability / Αγορά"><select data-testid="entry-purchase-mode" value={row.purchase_mode} onChange={e=>update('purchase_mode',e.target.value)}><option value="enquiry">{t('price_on_request')}</option><option value="purchase">{t('add_to_cart')}</option></select></Field></div></div>}</>}
 {tab==='content'&&kind==='events'&&row.review_note&&<Notice>{language==='el'?'Ιστορικό προσχέδιο: επιβεβαιώστε τη συμμετοχή της RTEQ, τα στοιχεία της εκδήλωσης και τα δικαιώματα περιεχομένου πριν από τη δημοσίευση.':'Historical draft: confirm RTEQ participation, event details and content rights before publishing.'}</Notice>}
 {tab==='content'&&kind==='events'&&<section className="event-editor-fields" data-testid="event-editor-fields"><h3>{language==='el'?'Στοιχεία εκδήλωσης':'Event details'}</h3><div className="form-grid"><Field label={language==='el'?'Έναρξη':'Starts at'}><input data-testid="entry-event-start" disabled={locationBlocks.length>0} type="datetime-local" value={row.event_starts_at} onChange={e=>update('event_starts_at',e.target.value)}/></Field><Field label={language==='el'?'Λήξη':'Ends at'}><input data-testid="entry-event-end" disabled={locationBlocks.length>0} type="datetime-local" value={row.event_ends_at} onChange={e=>update('event_ends_at',e.target.value)}/></Field><LocaleField label={language==='el'?'Χώρος':'Venue'} disabled={locationBlocks.length>0} value={row.venue} onChange={v=>update('venue',v)} id="entry-event-venue"/><LocaleField label={language==='el'?'Διοργανωτής':'Organizer'} value={row.event_organizer} onChange={v=>update('event_organizer',v)} id="entry-event-organizer"/><Field label={language==='el'?'Αυτόματος σύνδεσμος εγγραφής':'Automatic registration link'}><input data-testid="entry-event-registration" readOnly value={row.slug?'/events/'+row.slug+'/register':''} aria-label="Registration link"/></Field><Field label={language==='el'?'Κατάσταση':'Status'}><select data-testid="entry-event-status" value={row.event_status} onChange={e=>update('event_status',e.target.value)}><option value="scheduled">{language==='el'?'Προγραμματισμένη':'Scheduled'}</option><option value="postponed">{language==='el'?'Αναβλήθηκε':'Postponed'}</option><option value="cancelled">{language==='el'?'Ακυρώθηκε':'Cancelled'}</option><option value="completed">{language==='el'?'Ολοκληρώθηκε':'Completed'}</option></select></Field></div>{locationBlocks.length>0&&<p role="note" className="event-location-hint">{language==='el'?'Οι αρχικές πληροφορίες ημερομηνίας και χώρου προέρχονται από το πρόγραμμα των τοποθεσιών. Αλλάξτε τις ώρες/χώρους παρακάτω.':'Primary date, time and venue are derived from the location schedules. Edit those schedules below.'}</p>}<EventLocationScheduleEditor blocks={locationBlocks} onChange={onLocationsChange} greek={language==='el'} primaryVenue={row.venue} primaryStart={row.event_starts_at} primaryEnd={row.event_ends_at}/></section>}
  {tab==='content_blocks'&&<ContentBlocksEditor sections={row.sections||[]} onChange={sections=>update('sections',sections)} language={language}/>}
 {tab==='registrations'&&kind==='events'&&row.id&&<EventRegistrationRoster eventId={row.id} language={language}/>}
 {tab==='automations'&&kind==='events'&&row.id&&user.permissions.includes('marketing.write')&&<EventAutomationEditor key={row.id} eventId={row.id}/>}
 {tab==='seo'&&<><LocaleField label={t('seo_title')} value={row.seo_title} onChange={v=>update('seo_title',v)} id="entry-seo-title"/><LocaleField label={t('seo_description')} value={row.seo_description} onChange={v=>update('seo_description',v)} id="entry-seo-description" multiline/><label className="checkbox-label"><input data-testid="entry-noindex" type="checkbox" checked={row.noindex} onChange={e=>update('noindex',e.target.checked)}/>Noindex · exclude this page from search engines</label><div className="search-snippet"><small>{window.location.origin}/{entryBase(kind)}/{row.slug}</small><strong>{local(row.seo_title)||local(row.title)}</strong><p>{local(row.seo_description)||local(row.description)}</p></div></>}
  {tab==='preview'&&<div className="draft-preview" data-testid="draft-preview"><span className="draft-preview-label">{t('draft')} · NOINDEX</span>{row.image&&<img src={row.image} alt={local(row.alt)}/>}<h2>{local(row.title)}</h2><p>{local(row.description)}</p><div>{local(row.body)}</div><ContentBlocksPreview sections={row.sections||[]} local={local}/></div>}
 {tab==='history'&&(history.length?<div className="revision-list"><RevisionCompare history={history} current={savedRow.current}/>{history.map(h=><div key={h.id} data-testid={`revision-${h.id}`}><div><strong>v{h.snapshot.revision}</strong><DateText value={h.created_at}/><span>{h.snapshot.workflow}</span></div><Button variant="secondary small" data-testid={`restore-${h.id}`} disabled={busy||changed} onClick={async()=>{if(!await edit.ask('restore',local(row.title)||t(kind),h.snapshot?.revision))return;setBusy(true);try{const r=await api(`/cms/entries/${kind}/${row.id}/restore`,'POST',{revision_id:h.id,current_revision:row.revision});acceptEntry(r);setAction(null);onSaved();setTab('content');toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);}}}>{t('restore')}</Button></div>)}</div>:<Empty/>)}
 </fieldset>
 {edit.dialog}
 {changed&&row.id&&<small role="status">{language==='el'?'Αποθηκεύστε τις αλλαγές πριν τον έλεγχο':'Save your changes before review'}</small>}
 {action&&!changed&&<div className="review-inline">
  <h3>{t(action==='publish'?'approve_publish':action==='submit'?'submit_review':'withdraw')}</h3>
  <Field label={t('reason')}><textarea data-testid="entry-review-reason" value={reason} onChange={e=>setReason(e.target.value)}/></Field>
  <Button data-testid="entry-review-confirm" disabled={busy||reason.trim().length<3} onClick={()=>void reviewEntry(action)}>{t('continue')}<Check size={15}/></Button>
 </div>}
 <div className="entry-editor-actions"><div>{row.workflow&&<Badge value={row.workflow}/>}<span>v{row.revision}</span></div><Button variant="secondary small" data-testid="entry-save-draft" disabled={busy} onClick={save}>{t('save_draft')}<Save size={14}/></Button>{row.id&&<Button variant="secondary small" data-testid="entry-submit-review" disabled={busy||changed||row.workflow==='in_review'} onClick={()=>beginEntry('submit')}>{t('submit_review')}</Button>}{row.id&&canPublish&&row.workflow==='in_review'&&<Button variant="small" data-testid="entry-approve-publish" disabled={busy||changed} onClick={()=>beginEntry('publish')}>{t('approve_publish')}</Button>}{row.publication&&canPublish&&<button className="text-link" data-testid="entry-withdraw" disabled={busy||changed} onClick={()=>beginEntry('withdraw')}>{t('withdraw')}</button>}</div>
 </Modal>;
}

function EventRegistrationRoster({eventId,language}:{eventId:string;language:string}){
 const {user}=useApp();
 const canApprove=!!user?.roles?.some((role:string)=>role==='admin'||role==='super_admin');
 const [rows,setRows]=useState<any[]>([]),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const [contactId,setContactId]=useState(''),[contactMethod,setContactMethod]=useState('phone'),[contactNote,setContactNote]=useState('');
 const load=()=>api('/cms/events/'+encodeURIComponent(eventId)+'/registrations').then((r:any)=>setRows(r.items||[])).catch((e:any)=>setMessage(e.message));
 useResourceEffect(()=>{load();},[eventId]);
 const change=async(id:string,status:string)=>{
   setBusy(true);setMessage('');
   try{await api('/cms/event-registrations/'+id,'PATCH',{status});await load();}
   catch(e:any){setMessage(e.message);}
   finally{setBusy(false);}
 };
 const offer=async(id:string)=>{
   if(!window.confirm(language==='el'?'Έγκριση και αποστολή email για τη νέα ώρα;':'Approve and send a new-schedule offer email?'))return;
   setBusy(true);setMessage('');
   try{await api('/cms/event-registrations/'+encodeURIComponent(id)+'/schedule-offer','POST',{note:'Staff approved the revised published session'});await load();}
   catch(e:any){setMessage(e.message);}finally{setBusy(false);}
 };
 const acknowledge=async(id:string)=>{
   if(contactNote.trim().length<3){setMessage(language==='el'?'Γράψτε μια σύντομη σημείωση επαφής.':'Add a short contact note.');return;}
   setBusy(true);setMessage('');
   try{
     await api('/cms/event-registrations/'+encodeURIComponent(id)+'/contact-acknowledgement','POST',{method:contactMethod,note:contactNote.trim()});
     setContactId('');setContactNote('');await load();
   }catch(e:any){setMessage(e.message);}
   finally{setBusy(false);}
 };
 return <section data-testid="cms-event-registrations"><h3>{language==='el'?'Εγγραφές εκδήλωσης':'Event registrations'}</h3>
   <p>{rows.length} {language==='el'?'εγγραφές':'registrations'} · {rows.filter(r=>r.contact_required&&r.status==='registered').length} {language==='el'?'χρειάζονται επικοινωνία':'need contact'}</p>{message&&<p role="alert">{message}</p>}
   <div className="content-entry-list">{rows.map((row:any)=><article key={row.id} style={{padding:12,marginBottom:8,border:'1px solid #888',borderRadius:8}}>
     <strong>{row.contact?.full_name||row.email_key}</strong><p>{row.contact?.email||''} · {row.contact?.phone||''}</p>
     {row.contact?.business_name&&<p>{row.contact.business_name}</p>}
     <p>{row.session_snapshot?.location?.[language]||row.session_snapshot?.location?.en||''} · {new Date(row.session_snapshot?.starts_at).toLocaleString(language==='el'?'el-CY':'en-CY')}</p>
     {row.contact_required&&row.status==='registered'&&<div className="event-followup-needed" data-testid="event-contact-required">
       <strong>{language==='el'?'Απαιτείται προσωπική ενημέρωση':'Personal follow-up required'}</strong>
       <p>{language==='el'?'Η αρχική κράτηση μπορεί να μην ισχύει πλέον. Μην υποθέτετε ότι ο πελάτης έχει συμφωνήσει στη νέα ώρα.':'The original booking may no longer be valid. Do not assume the registrant agreed to the new schedule.'} ({row.contact_reason})</p>
       {row.current_session&&<p>{language==='el'?'Νέα δημοσιευμένη ώρα':'Current published time'}: {row.current_session.location?.[language]||row.current_session.location?.en||''} · {new Date(row.current_session.starts_at).toLocaleString(language==='el'?'el-CY':'en-CY')}</p>}
       {contactId===row.id?<div className="event-contact-acknowledge">
         <label>{language==='el'?'Τρόπος επικοινωνίας':'Contact method'} <select value={contactMethod} onChange={e=>setContactMethod(e.target.value)}><option value="phone">{language==='el'?'Τηλέφωνο':'Phone'}</option><option value="email">Email</option><option value="in_person">{language==='el'?'Προσωπικά':'In person'}</option><option value="other">{language==='el'?'Άλλο':'Other'}</option></select></label>
         <label>{language==='el'?'Σημείωση επικοινωνίας':'Contact note'} <textarea minLength={3} maxLength={1000} value={contactNote} onChange={e=>setContactNote(e.target.value)} placeholder={language==='el'?'Τι ενημερώσατε τον συμμετέχοντα;':'What did you tell the registrant?'}/></label>
         <button type="button" disabled={busy||contactNote.trim().length<3} onClick={()=>acknowledge(row.id)}>{language==='el'?'Καταχώριση επικοινωνίας':'Record completed contact'}</button>
         <button type="button" disabled={busy} onClick={()=>{setContactId('');setContactNote('');}}>{language==='el'?'Άκυρο':'Cancel'}</button>
       </div>:<button type="button" disabled={busy} onClick={()=>{setContactId(row.id);setContactNote('');}}>{language==='el'?'Καταχώριση ενημέρωσης':'Log contact with registrant'}</button>}
     </div>}
     {row.schedule_acceptance_status==='pending'&&row.status==='registered'&&<div data-testid="schedule-acceptance-pending"><strong>{language==='el'?'Εκκρεμεί αποδοχή νέας ώρας':'New schedule awaiting acceptance'}</strong><p>{language==='el'?'Η καταχώριση επικοινωνίας δεν ισοδυναμεί με αποδοχή.':'Logging contact is not customer acceptance.'}</p>{row.schedule_offer?<p>{language==='el'?'Προσφορά σε επεξεργασία':'Schedule offer'}: {row.schedule_offer.delivery_status}</p>:canApprove&&row.current_session&&<button type="button" disabled={busy} onClick={()=>offer(row.id)}>{language==='el'?'Έγκριση και αποστολή νέας ώρας':'Approve and email revised schedule'}</button>}</div>}
     <label>{language==='el'?'Κατάσταση':'Status'} <select disabled={busy||row.status!=='registered'} value={row.status} onChange={e=>change(row.id,e.target.value)}>
       {['registered','attended','no_show','cancelled'].map(status=><option key={status} value={status}>{status}</option>)}
     </select></label>
   </article>)}</div>
 </section>;
}

function MenuEditor({data,onChange}:{data:any;onChange:(v:any)=>void}){const{t,local}=useApp();const[group,setGroup]=useState('public_nav');const rows=data[group];const update=(i:number,k:string,v:any)=>onChange({...data,[group]:rows.map((n:any,j:number)=>j===i?{...n,[k]:v}:n)});return <><div className="segment nav-segment">{['public_nav','admin_nav','portal_nav'].map((g,i)=><button key={g} data-testid={`menu-group-${g}`} className={group===g?'active':''} onClick={()=>setGroup(g)}>{t(['website','workspace','portal'][i])}</button>)}</div>{rows.map((n:any,i:number)=><div className="menu-editor-item" key={n.id}><div className="menu-item-top"><strong>{n.label?local(n.label):t(n.label_key)}</strong><label className="checkbox-label"><input data-testid={`menu-visible-${n.id}`} type="checkbox" checked={n.visible} onChange={e=>update(i,'visible',e.target.checked)}/>{t('visible')}</label>{[-1,1].map(d=><button key={d} data-testid={`menu-${n.id}-${d===-1?'up':'down'}`} aria-label={t(d===-1?'move_up':'move_down')} disabled={i+d<0||i+d>=rows.length} onClick={()=>{const a=[...rows];[a[i],a[i+d]]=[a[i+d],a[i]];onChange({...data,[group]:a});}}>{d===-1?<ChevronUp size={15}/>:<ChevronDown size={15}/>}</button>)}{group==='public_nav'&&<button data-testid={`menu-remove-${n.id}`} aria-label={t('delete')} onClick={()=>onChange({...data,[group]:rows.filter((_:any,j:number)=>j!==i)})}><Trash2 size={15}/></button>}</div>{group==='public_nav'&&<><LocaleField label={t('label')} value={n.label||{en:data.labels.en[n.label_key],el:data.labels.el[n.label_key]}} onChange={v=>update(i,'label',v)} id={`menu-label-${n.id}`}/><Field label={t('path')}><input data-testid={`menu-path-${n.id}`} value={n.path} onChange={e=>update(i,'path',e.target.value)}/></Field></>}</div>)}{group==='public_nav'&&<Button data-testid="cms-add-menu" variant="secondary" onClick={()=>onChange({...data,public_nav:[...rows,{id:'menu-'+Date.now(),label_key:'',label:{en:'',el:''},path:'/pages/',icon:'globe',visible:true,permission:null}]})}><Plus size={16}/>{t('create')}</Button>}</>;}

function MediaManager(){const{t,error,language}=useApp();const[rows,setRows]=useState<any[]>([]),[busy,setBusy]=useState(false),[mediaProgress,setMediaProgress]=useState(0),[editing,setEditing]=useState<any>(null);const[storageStatus,setStorageStatus]=useState<{status:string;backend:string;attachment_scanner_ready?:boolean}|null>(null);const load=()=>api('/cms/media').then(setRows).catch(error);useResourceEffect(()=>{load();api('/cms/media/storage-status').then(setStorageStatus).catch(()=>setStorageStatus({status:'unavailable',backend:'unknown'}));},[]);return <>{storageStatus&&<p role="status" data-testid="cms-media-storage-status" className={storageStatus.status==='ready'?'cms-storage-ready':'cms-storage-warning'}>{storageStatus.status==='ready'?(language==='el'?'Ο αποθηκευτικός χώρος εικόνων είναι έτοιμος.':'Image storage is ready.'):(storageStatus.status==='credentials_available'?(language==='el'?'Χρησιμοποιείται εξωτερική αποθήκευση· απαιτείται δοκιμή μεταφόρτωσης.':'External storage selected; verify with a test upload.'):(language==='el'?'Η αποθήκευση εικόνων δεν είναι διαθέσιμη. Ελέγξτε τον τόμο αποθήκευσης στο Hostinger.':'Image storage is unavailable. Check the Hostinger media volume.'))}</p>}{storageStatus?.attachment_scanner_ready===false&&<p role="status" className="cms-storage-warning" data-testid="cms-attachment-scanner-status">{language==='el'?'Ο έλεγχος ασφαλείας αρχείων δεν έχει ρυθμιστεί. Οι φωτογραφίες πελατών και τα συνημμένα θα παραμείνουν σε καραντίνα.':'Attachment malware scanning is not configured. Customer photos and private attachments will remain quarantined until a scanner is available.'}</p>}<div className="content-list-heading"><h2>{t('media')}</h2><label className="btn small media-upload-label"><ImagePlus size={16}/>{busy?`${t('loading')} ${mediaProgress}%`:t('create')}<input data-testid="cms-media-upload" type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={async e=>{const f=e.target.files?.[0];if(!f)return;setBusy(true);try{setMediaProgress(0);await uploadFileWithProgress('/cms/media',f,undefined,{},percent=>setMediaProgress(percent));load();toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);setMediaProgress(0);e.target.value='';}}}/></label></div>{busy&&<output role="status" aria-live="polite" data-testid="cms-media-upload-progress">{mediaProgress}%</output>}{rows.length?<div className="media-library-grid">{rows.map(r=><article key={r.id}><img src={r.url} alt={r.alt.en||r.name}/><strong>{r.name}</strong><small>{r.width} × {r.height} · {(r.size/1024).toFixed(0)} KB</small><div><button data-testid={`media-copy-${r.id}`} onClick={()=>{navigator.clipboard.writeText(r.url).then(()=>toast.success(r.url));}} aria-label="Copy image URL"><Copy size={15}/></button><Button variant="secondary small" data-testid={`media-edit-${r.id}`} onClick={()=>setEditing(r)}>{t('edit')}</Button></div></article>)}</div>:<Empty/>}<Modal open={!!editing} onClose={()=>setEditing(null)} title={t('media')}>{editing&&<form onSubmit={async e=>{e.preventDefault();try{await api('/cms/media/'+editing.id,'PUT',{name:editing.name,alt:editing.alt,archived:editing.archived});setEditing(null);load();toast.success(t('saved'));}catch(e){error(e);}}}><Field label={t('name')}><input data-testid="media-name" value={editing.name} onChange={e=>setEditing({...editing,name:e.target.value})}/></Field><LocaleField label="Alt text" value={editing.alt} onChange={v=>setEditing({...editing,alt:v})} id="media-alt"/><Field label={t('image')}><input data-testid="media-url" readOnly value={editing.url}/></Field><label className="checkbox-label"><input type="checkbox" data-testid="media-archive" checked={editing.archived} onChange={e=>setEditing({...editing,archived:e.target.checked})}/>{t('delete')}</label><FormActions busy={false} onClose={()=>setEditing(null)}/></form>}</Modal></>;}

function RedirectManager(){const{t,error}=useApp();const[rows,setRows]=useState<any[]>([]),[f,setF]=useState({old_path:'',destination:'',status:301,active:true}),[busy,setBusy]=useState(false);const load=()=>api('/cms/redirects').then(setRows).catch(error);useResourceEffect(()=>{load();},[]);return <section className="cms-settings-group"><h2>URL redirects · 301 / 302</h2><form className="redirect-form" onSubmit={async e=>{e.preventDefault();setBusy(true);try{await api('/cms/redirects','POST',f);load();toast.success(t('saved'));}catch(e){error(e);}finally{setBusy(false);}}}><Field label="Old path"><input data-testid="redirect-old-path" required placeholder="/old-article" value={f.old_path} onChange={e=>setF({...f,old_path:e.target.value})}/></Field><Field label="Destination"><input data-testid="redirect-destination" required placeholder="/knowledge/article" value={f.destination} onChange={e=>setF({...f,destination:e.target.value})}/></Field><Field label={t('status')}><select data-testid="redirect-status" value={f.status} onChange={e=>setF({...f,status:Number(e.target.value)})}><option value={301}>301 Permanent</option><option value={302}>302 Temporary</option></select></Field><Button data-testid="redirect-save" disabled={busy}>{t('save')}</Button></form><div className="redirect-list">{rows.map((r,i)=><div key={r.old_path} data-testid={`redirect-${i}`}><code>{r.old_path}</code><ArrowUpRight size={14}/><code>{r.destination}</code><Badge value={String(r.status)}/><small>{r.hit_count||0} hits</small><button data-testid={`redirect-toggle-${i}`} onClick={async()=>{try{await api('/cms/redirects','POST',{old_path:r.old_path,destination:r.destination,status:r.status,active:!r.active});load();}catch(e){error(e);}}}>{r.active===false?t('enabled'):t('revoke')}</button></div>)}</div></section>;}

function ReviewQueue({onOpen}:{onOpen:(kind:string,row:any)=>void}){const{t,local,error}=useApp();const[rows,setRows]=useState<any[]>([]);useResourceEffect(()=>{Promise.all(KINDS.map(k=>api('/cms/entries/'+k).then(r=>r.map((x:any)=>({...x,kind:k}))))).then(all=>setRows(all.flat().filter(r=>r.workflow==='in_review'))).catch(error);},[]);return <><div className="content-list-heading"><h2>{t('review_queue')}</h2><span>{rows.length}</span></div>{rows.length?<div className="content-entry-list">{rows.map(r=><button key={r.id} data-testid={`review-entry-${r.id}`} onClick={()=>onOpen(r.kind,r)}><FileText size={25}/><span><strong>{local(r.title)}</strong><small>{r.kind} · v{r.revision}</small></span><Badge value={r.workflow}/><Eye size={17}/></button>)}</div>:<Empty/>}</>;}
