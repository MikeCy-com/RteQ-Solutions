import React,{useState} from 'react';
import {KeyRound,ShieldCheck,Settings2,ArrowRight,Check,LockKeyhole} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {AiNav} from '../components/AiShared';
import {PageHeading,Button,Field,Modal,Badge,Notice,DateText} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import {chatGuides} from '../chat-guides';
import '../ai.css';

export default function AiSettings({embedded=false}:{embedded?:boolean}){
 const{t,language}=useApp();const el=language==='el';
 const[data,setData]=useState<any>(null),[selected,setSelected]=useState('');
 const[provider,setProvider]=useState<any>(null),[policy,setPolicy]=useState<any>(null);
 const[apiKey,setApiKey]=useState(''),[clear,setClear]=useState(false),[busy,setBusy]=useState(false);
 const[failure,setFailure]=useState<any>(null),[action,setAction]=useState<'provider'|'gateway'|null>(null);
 const[proof,setProof]=useState({current_password:'',current_code:''});
 const savedPolicy=(d:any)=>({...(d.can_manage_learning?{website_faq_enabled:d.website_faq_enabled??false,learn_from_staff:d.learn_from_staff??false,fresh_chat_sources_only:d.fresh_chat_sources_only??false,use_approved_resolutions:d.use_approved_resolutions??false,ticket_classification:d.ticket_classification??true,multilingual_guides:d.multilingual_guides??true,device_recommendations:d.device_recommendations??true,reset_learning:false}:{}),active_provider:d.active_provider,enabled:d.enabled,knowledge_only_enabled:d.knowledge_only_enabled??true,daily_limit:d.daily_limit,max_output_tokens:d.max_output_tokens,timeout_seconds:d.timeout_seconds,revision:d.revision});
 const accept=(d:any)=>{
  setData(d);
  setPolicy(savedPolicy(d));
  const next=d.providers.find((x:any)=>x.id===(selected||d.active_provider))||d.providers[0];setSelected(next.id);setProvider(next);setApiKey('');setClear(false);
 };
 useResourceEffect(()=>{api('/ai/settings').then(accept).catch(setFailure);},[]);
 const choose=(id:string)=>{setSelected(id);setProvider(data.providers.find((p:any)=>p.id===id));setApiKey('');setClear(false);setFailure(null);};
 const active=data?.providers.find((p:any)=>p.id===data.active_provider);
 const policyProvider=data?.providers.find((p:any)=>p.id===policy?.active_provider);
 const ready=!!(active?.key_configured&&active?.validated);
 const mode=data?.enabled&&ready?(el?'Παραγωγή με μοντέλο':'Model generation'):(data?.knowledge_only_enabled??true)?(el?'Μόνο εγκεκριμένες γνώσεις':'Approved knowledge only'):(el?'Ανενεργό':'Off');
 const policyDirty=policy&&Object.keys(policy).some(k=>policy[k]!== (savedPolicy(data) as any)[k]);
 const limitsValid=policy&&[[policy.daily_limit,1,500],[policy.max_output_tokens,300,4000],[policy.timeout_seconds,15,120]].every(([v,min,max])=>Number.isInteger(v)&&v>=min&&v<=max);
 const begin=(a:'provider'|'gateway')=>{setProof({current_password:'',current_code:''});setAction(a);setFailure(null);};
 const close=()=>{if(!busy){setAction(null);setProof({current_password:'',current_code:''});}};
 const validateSaved=async()=>{
  setBusy(true);setFailure(null);
  try{accept(await api('/ai/settings/providers/'+provider.id+'/validate','POST'));toast.success(t('verified'));}
  catch(e){
   setFailure(e);
   try{accept(await api('/ai/settings'));}catch{setData(null);}
  }finally{setBusy(false);}
 };
 const confirm=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setFailure(null);
  try{
   const d=action==='provider'
    ?await api('/ai/settings/providers/'+provider.id,'PUT',{...proof,model:provider.model,base_url:provider.base_url,api_key:apiKey||null,clear_key:clear,revision:provider.revision,structured_output:provider.structured_output,usage_stream:provider.usage_stream})
    :await api('/ai/settings','PUT',{...proof,...policy});
   accept(d);setAction(null);setProof({current_password:'',current_code:''});toast.success(t('saved'));
  }catch(e){setFailure(e);}finally{setBusy(false);}
 };
 const original=data?.providers.find((p:any)=>p.id===selected);
 const dirty=provider&&(apiKey||clear||['model','base_url','structured_output','usage_stream'].some(k=>provider[k]!==original?.[k]));
 return <>
  {!embedded&&<><PageHeading title={t('ai_provider_settings')} subtitle={t('ai_no_universal_fallback')}/><AiNav/></>}
  <InlineError error={!action?failure:null} id="ai-settings-error"/>
  {data&&provider&&<section className="ai-panel-heading" data-testid="ai-live-mode">
   <div><h2>{el?'Τρέχουσα λειτουργία':'Current answer mode'} · {mode}</h2>
    {typeof data.approved_public_articles==='number'&&<p>{el?'Εγκεκριμένα δημόσια άρθρα':'Approved public articles'} · {data.approved_public_articles}</p>}
    {data.approved_public_articles===0&&<Notice>{el?'Εγκρίνετε δημόσιο περιεχόμενο στη βάση γνώσεων πριν από τη δοκιμή.':'Approve a website-visible customer article in the knowledge base before testing public answers.'}</Notice>}
    <p><a className="text-link" href="/workspace/messages?tab=live">{el?'Ζωντανές συνομιλίες και ρυθμίσεις':'Live inbox, greeting, hours & quick replies'}</a> · <a className="text-link" href="/workspace/settings/integrations/ai/knowledge">{el?'Βάση γνώσεων':'Review public knowledge'}</a></p>
    <p>{active?.name} · {active?.model} · {active?.key_configured?t('ai_key_stored'):(el?'Χρειάζεται κλειδί':'Key required')} · {active?.validated?t('verified'):(el?'Απαιτείται έλεγχος':'Validation required')}</p>
    <p>{el?'Αποθηκεύστε και ελέγξτε τον πάροχο. Επιλέξτε τον ως ενεργό, ενεργοποιήστε την παραγωγή και αποθηκεύστε.':'Save and validate a provider, choose it as active, enable generation and save. Editing the active provider turns generation off until you validate and enable it again.'}</p>
   </div>
  </section>}
  {data?.can_manage_learning&&<AssistantInsights el={el}/>}
  {data&&provider&&<div className="ai-settings-layout">
   <section className="ai-provider-section">
    <div className="ai-panel-heading"><KeyRound size={19}/><h2>{t('ai_provider')}</h2></div>
    <div className="ai-provider-picker">{data.providers.map((p:any)=><button key={p.id} disabled={busy||!!dirty} data-testid={`ai-provider-${p.id}`} className={selected===p.id?'selected':''} onClick={()=>choose(p.id)}><span>{p.name}</span><Badge value={p.validated?'verified':p.key_configured?'unverified':'inactive'}/></button>)}</div>
    <div className="ai-provider-form">
     <div className="ai-provider-status"><strong>{provider.name}</strong><span data-testid="ai-key-state"><LockKeyhole size={14}/>{t(provider.key_configured?'ai_key_stored':'ai_key_missing')}</span></div>
     <Field label={t('ai_model')}><input data-testid="ai-provider-model" disabled={busy||policyDirty} value={provider.model} maxLength={160} onChange={e=>setProvider({...provider,model:e.target.value})}/></Field>
     <Field label={t('ai_base_url')}><input data-testid="ai-provider-url" disabled={busy||policyDirty} value={provider.base_url} readOnly={provider.protocol!=='compatible'} onChange={e=>setProvider({...provider,base_url:e.target.value})} placeholder="https://"/></Field>
     <Field label={t(provider.key_configured?'ai_replace_key':'ai_api_key')}><input data-testid="ai-provider-key" disabled={busy||policyDirty||clear} type="password" autoComplete="new-password" value={apiKey} onChange={e=>setApiKey(e.target.value)} maxLength={1000} placeholder={provider.key_configured?'••••••••':''}/></Field>
     {provider.key_configured&&<label className="checkbox-label"><input data-testid="ai-provider-clear-key" disabled={busy||policyDirty||!!apiKey} type="checkbox" checked={clear} onChange={e=>setClear(e.target.checked)}/>{t('ai_clear_key')}</label>}
     <label className="checkbox-label"><input data-testid="ai-provider-schema" disabled={busy||policyDirty} type="checkbox" checked={provider.structured_output} onChange={e=>setProvider({...provider,structured_output:e.target.checked})}/>{t('ai_structured_output')}</label>
     {provider.protocol==='compatible'&&<label className="checkbox-label"><input data-testid="ai-provider-stream-usage" disabled={busy||policyDirty} type="checkbox" checked={provider.usage_stream} onChange={e=>setProvider({...provider,usage_stream:e.target.checked})}/>{t('ai_stream_usage')}</label>}
     {!!dirty&&<Button variant="secondary" disabled={busy} onClick={()=>choose(selected)}>{el?'Απόρριψη αλλαγών':'Discard provider changes'}</Button>}
     <div className="ai-settings-actions">
      <Button data-testid="ai-save-provider" disabled={busy||policyDirty||!dirty||!provider.model||!provider.base_url||!!(clear&&apiKey)} onClick={()=>begin('provider')}>{t('ai_save_provider')}<ArrowRight size={15}/></Button>
      <Button variant="secondary" data-testid="ai-validate-provider" disabled={busy||policyDirty||!provider.key_configured||!!dirty} onClick={validateSaved}><ShieldCheck size={15}/>{t('ai_test_provider')}</Button>
     </div>
     {provider.validated_at&&<small data-testid="ai-provider-validated-at">{t('verified')}: <DateText value={provider.validated_at}/></small>}
    </div>
   </section>
   <section className="ai-gateway-policy">
    <div className="ai-panel-heading"><Settings2 size={18}/><h2>{t('ai_gateway')}</h2><Badge value={data.enabled?'active':'inactive'}/></div>
    <div className="ai-policy-body">
     <Field label={t('ai_active_provider')}><select data-testid="ai-active-provider" disabled={busy||!!dirty} value={policy.active_provider} onChange={e=>setPolicy({...policy,active_provider:e.target.value,enabled:false})}>{data.providers.map((p:any)=><option key={p.id} value={p.id} label={p.name}/>)}</select></Field>
     <label className="checkbox-label ai-enable-switch"><input data-testid="ai-enable-generation" type="checkbox" checked={policy.enabled} disabled={!policyProvider?.validated||!policyProvider?.key_configured||busy||!!dirty} onChange={e=>setPolicy({...policy,enabled:e.target.checked})}/>{t('ai_enable')}</label>
     <p>{t('ai_enable_note')}</p>
     <label className="checkbox-label"><input type="checkbox" data-testid="ai-knowledge-only" disabled={busy||!!dirty} checked={policy.knowledge_only_enabled} onChange={e=>setPolicy({...policy,knowledge_only_enabled:e.target.checked})}/>{el?'Χρήση εγκεκριμένων γνώσεων όταν η παραγωγή είναι ανενεργή':'Allow approved knowledge answers when generation is off or unavailable at startup'}</label>
     {data.can_manage_learning&&<fieldset className="assistant-controls">
      <legend>{el?'Εκμάθηση βοηθού':'Assistant learning'}</legend>
      <label className="checkbox-label"><input type="checkbox" data-testid="website-faq-enabled" disabled={busy||!!dirty} checked={policy.website_faq_enabled} onChange={event=>setPolicy({...policy,website_faq_enabled:event.target.checked})}/>{el?'Απαντήσεις από δημοσιευμένες συχνές ερωτήσεις του ιστοτόπου':'Answer matching questions from current published website FAQs'}</label>
      <label className="checkbox-label"><input type="checkbox" data-testid="fresh-chat-sources" disabled={busy||!!dirty} checked={policy.fresh_chat_sources_only} onChange={event=>setPolicy({...policy,fresh_chat_sources_only:event.target.checked})}/>{el?'Χρήση άρθρων που εγκρίθηκαν τις τελευταίες 180 ημέρες στη συνομιλία':'Use only articles approved within 180 days for website chat answers'}</label>
      {[
       ['use_approved_resolutions','Use separately reviewed support resolutions in assistant answers','Χρήση εγκεκριμένων λύσεων υποστήριξης'],
       ['ticket_classification','Suggest ticket topics to staff without changing cover or priority','Αυτόματη ταξινόμηση αιτημάτων χωρίς αλλαγή κάλυψης ή προτεραιότητας'],
       ['multilingual_guides','Offer guided help in Bulgarian, German, French, Italian, Spanish, Polish and Romanian','Καθοδήγηση στα βουλγαρικά, γερμανικά, γαλλικά, ιταλικά, ισπανικά, πολωνικά και ρουμανικά'],
       ['device_recommendations','Show compatible products for registered tools','Προτάσεις για καταχωρημένα εργαλεία']
      ].map(([key,en,gr])=><label key={key} className="checkbox-label"><input type="checkbox" data-testid={'policy-'+key} disabled={busy||!!dirty} checked={policy[key]} onChange={event=>setPolicy({...policy,[key]:event.target.checked})}/>{el?gr:en}</label>)}
      <label className="checkbox-label"><input type="checkbox" data-testid="learn-from-staff" disabled={busy||!!dirty} checked={policy.learn_from_staff} onChange={event=>setPolicy({...policy,learn_from_staff:event.target.checked})}/>{el?'Προτεραιότητα σε δημόσια άρθρα που αναφέρουν τεχνικοί και διαχειριστές':'Prioritise public articles cited by technicians and administrators'}</label>
      <p>{el?'Μόνο εγκεκριμένα άρθρα, χωρίς αντιγραφή μηνυμάτων. Τα τεχνικά θέματα παραπέμπονται στην ομάδα.':'The assistant uses current approved articles and published shop listings. Staff links and matching public passages improve ranking. Private replies stay private. Specialist work goes to the team.'}</p>
      <p>{el?'Πρόσφατες αναφορές (έως 200)':'Recent matches (up to 200)'} · {el?'Συνομιλίες':'Chat'} {data.learning_counts?.chat||0} · {el?'Μηνύματα':'Messages'} {data.learning_counts?.message||0} · {el?'Υποστήριξη':'Support'} {data.learning_counts?.support||0}</p>
      <label className="checkbox-label"><input type="checkbox" disabled={busy||!!dirty} checked={policy.reset_learning} onChange={event=>setPolicy({...policy,reset_learning:event.target.checked})}/>{el?'Διαγραφή αναφορών κατά την αποθήκευση':'Clear ranking history on save'}</label>
     </fieldset>}
     {!policy.enabled&&!policy.knowledge_only_enabled&&<Notice>{el?'Οι απαντήσεις θα απενεργοποιηθούν.':'Both answer modes will be off.'}</Notice>}
     {!limitsValid&&<Notice>{el?'Ελέγξτε τα όρια.':'Use 1–500 requests, 300–4,000 output tokens and 15–120 seconds.'}</Notice>}
     {[['daily_limit','ai_daily_limit',1,500],['max_output_tokens','ai_max_tokens',300,4000],['timeout_seconds','ai_timeout',15,120]].map(([key,label,min,max])=><Field key={String(key)} label={t(String(label))}><input data-testid={`ai-policy-${key}`} type="number" disabled={busy||!!dirty} min={Number(min)} max={Number(max)} value={policy[String(key)]} onChange={e=>setPolicy({...policy,[String(key)]:Number(e.target.value)})}/></Field>)}
     {policyDirty&&<Button variant="secondary" disabled={busy} onClick={()=>setPolicy(savedPolicy(data))}>{el?'Απόρριψη αλλαγών πολιτικής':'Discard policy changes'}</Button>}
     <Button data-testid="ai-save-gateway" disabled={busy||!!dirty||!limitsValid||!policyDirty} onClick={()=>begin('gateway')}>{t('save')}<Check size={15}/></Button>
    </div>
    <Notice>{t('ai_compatibility_note')}</Notice>
   </section>
  </div>}
  <Modal open={!!action} onClose={close} title={t('security')} description={t('step_up_explanation')}>
   <InlineError error={failure} id="ai-settings-proof-error"/>
   <form onSubmit={confirm}>
    <Field label={t('current_password')}><input data-testid="ai-settings-current-password" type="password" autoComplete="current-password" required value={proof.current_password} onChange={e=>setProof({...proof,current_password:e.target.value})}/></Field>
    <Field label={t('security_code_or_recovery')}><input data-testid="ai-settings-current-code" required autoComplete="one-time-code" maxLength={64} value={proof.current_code} onChange={e=>setProof({...proof,current_code:e.target.value.slice(0,64)})}/></Field>
    <div className="form-actions"><Button variant="secondary" type="button" data-testid="ai-settings-proof-cancel" disabled={busy} onClick={close}>{t('cancel')}</Button><Button data-testid="ai-settings-proof-confirm" disabled={busy}>{t('save')}<Check size={15}/></Button></div>
   </form>
  </Modal>
 </>;
}

function AssistantInsights({el}:{el:boolean}){
 const [report,setReport]=useState<any>(null),[busy,setBusy]=useState(false),[failed,setFailed]=useState(false);
 const t=(en:string,gr:string)=>el?gr:en;
 const load=async()=>{if(busy)return;setBusy(true);setFailed(false);
  try{setReport(await api('/ai/settings/insights'));}catch{setFailed(true);}finally{setBusy(false);}
 };
 const labels:Record<string,string>={product:t('Product','Προϊόν'),hours:t('Hours','Ωράριο'),location:t('Location','Τοποθεσία'),key_quote:t('Key quote','Προσφορά κλειδιού'),general:t('General','Γενικά')};
 return <section className="detail-section" data-testid="assistant-insights">
  <h2>{t('Assistant performance · 30 days','Απόδοση βοηθού · 30 ημέρες')}</h2>
  <Button type="button" variant="secondary small" disabled={busy} onClick={load}>{report?t('Refresh','Ανανέωση'):t('Check coverage and usage','Έλεγχος κάλυψης και χρήσης')}</Button>
  {failed&&<Notice>{t('Refresh failed. Previous data may be stale.','Η ανανέωση απέτυχε.')}</Notice>}
  {report&&<>
   <div className="shop-kpis">{[['knowledge','Article answers','Απαντήσεις άρθρων'],['guided','Guided replies','Καθοδηγούμενες απαντήσεις'],
    ['handoff','All handoffs','Παραπομπές'],['requested','Agent requested','Αίτημα εκπροσώπου'],['specialist','Specialist needed','Χρειάζεται τεχνικός'],
    ['unanswered','No confirmed answer','Χωρίς επιβεβαιωμένη απάντηση']].map(([key,en,gr])=><div key={key}><strong>{report[key]}</strong> {t(en,gr)}</div>)}</div>
   <p>{t('Recorded AI runs','Καταγεγραμμένες εκτελέσεις')} {report.runs} · {report.failed} {t('failed','αποτυχίες')} · {report.tokens} tokens ({report.metered} {t('metered runs','μετρημένες εκτελέσεις')})</p>
   <p>{t('Topics to review','Θέματα για έλεγχο')} · {Object.keys(report.topics).sort((a,b)=>report.topics[b]-report.topics[a]).map(k=>labels[k]+' '+report.topics[k]).join(' · ')||'—'}</p>
   <h3>{t('Live agent queue','Αναμονή εκπροσώπου')}</h3>
   <div className="shop-kpis" data-testid="assistant-inbox-stats">
    <a className="text-link" href="/workspace/messages?tab=live&queue=waiting_agent"><strong>{report.awaiting_agent}</strong> {t('Waiting for an agent','Αναμονή εκπροσώπου')}</a>
    <div><strong>{report.waiting_15m}</strong> {t('Waiting 15 minutes or more','Αναμονή τουλάχιστον 15 λεπτών')}</div>
    <div><strong>{report.assigned}</strong> {t('Assigned conversations','Ανατεθειμένες συνομιλίες')}</div>
   </div>
   <small>{t('Wait time counts chats with a recorded queue time.','Η διάρκεια υπολογίζεται για συνομιλίες με γνωστή ώρα εισόδου.')}</small>
   {report.review?.pending!==undefined&&<>
    <h3>{t('Knowledge review','Έλεγχος γνώσεων')}</h3>
    <div className="shop-kpis" data-testid="assistant-review-stats">
     {[['pending','Awaiting approval','Προς έγκριση'],['changes','Updated drafts','Αλλαγές σε άρθρα'],['resolutions','Support resolutions','Λύσεις υποστήριξης'],['due','Public review due','Δημόσια άρθρα προς επανέλεγχο']].map(([key,en,gr])=>
      <a key={key} className="text-link" href={'/workspace/knowledge?review='+key}><strong>{report.review[key]}</strong> {t(en,gr)}</a>)}
    </div>
    <small>{t('Shared articles only. Updated drafts and support resolutions can overlap.','Μόνο κοινόχρηστα άρθρα. Οι κατηγορίες μπορεί να επικαλύπτονται.')}</small>
   </>}
   {!!Object.keys(report.languages||{}).length&&<>
    <h3>{t('Assistant replies by language · 30 days','Απαντήσεις ανά γλώσσα · 30 ημέρες')}</h3>
    <div className="table-wrap"><table data-testid="assistant-language-stats">
     <thead><tr><th>{t('Language','Γλώσσα')}</th><th>{t('Replies','Απαντήσεις')}</th><th>{t('Of which handed off','Από αυτές με παραπομπή')}</th></tr></thead>
     <tbody>{Object.keys(report.languages).sort().map(code=><tr key={code}><td>{chatGuides[code]?.name||(code==='el'?'Ελληνικά':'English')}</td>
      <td>{report.languages[code].answers}</td><td>{report.languages[code].handoffs}</td></tr>)}</tbody></table></div>
   </>}
   <p>{t('Last checked','Τελευταίος έλεγχος')} <DateText value={report.as_of}/></p>
   <small>{t('Handoff reasons are counted from the date tracking began. Token totals include only runs with reported usage.','Οι λόγοι παραπομπής μετρώνται από την έναρξη καταγραφής. Μόνο διαθέσιμες μετρήσεις token.')}</small>
  </>}
 </section>;
}
