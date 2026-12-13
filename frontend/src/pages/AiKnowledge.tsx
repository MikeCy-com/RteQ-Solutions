import {useEditConfirmation} from '../components/EditConfirmation';
import React,{useState} from 'react';
import {Link,useLocation,useSearchParams} from 'react-router-dom';
import {Plus,BookOpen,ShieldCheck,Pencil,Check,ArrowRight,Globe2,BrainCircuit,Eye} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {PageHeading,Button,Field,Modal,Badge,Notice,Empty,SearchInput} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import {AI_ADMIN_ROOT} from '../ai-paths';
import {KnowledgeReview,needsAnotherReviewer,queues} from '../components/KnowledgeReview';
import '../ai.css';
import '../ai-corrections.css';

const textFields=['title','content','description','alt','seo_title','seo_description'];
const emptyArticle={title:'',category:'general',content:'',tags:[] as string[],language:'en',visibility:'customer',customer_id:null,revision:1,
 translations:{},slug:'',description:'',image:'',alt:'',seo_title:'',seo_description:'',noindex:false,source_url:'',order:0};

export default function KnowledgeBase(){
 const edit=useEditConfirmation();
 const{user,t,error,language}=useApp();const[params,setParams]=useSearchParams();const portal=useLocation().pathname.startsWith('/portal');
 const canManage=user.permissions.includes('knowledge.write'),canApprove=user.permissions.includes('ai.knowledge.approve'),canPublish=canManage&&user.permissions.includes('cms.publish');
 const[rows,setRows]=useState<any[]>([]),[customers,setCustomers]=useState<any[]>([]),[cid,setCid]=useState(params.get('customer')||(!canManage?user.customer_ids?.[0]:'')||''),[q,setQ]=useState('');
 const[editing,setEditing]=useState<any>(null),[editLang,setEditLang]=useState('en'),[review,setReview]=useState<any>(null),[ack,setAck]=useState(false),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[failure,setFailure]=useState<any>(null),[reading,setReading]=useState<any>(null);
 const requested=params.get('review')||'all';
 const queue=canManage&&queues.some(([key])=>key===requested)?requested:'all';
 const due=queue==='due';
 const [page,setPage]=useState(0),[version,refresh]=useState(0),[loading,setLoading]=useState(false);
 const load=()=>refresh(old=>old+1);
 const lookup=new URLSearchParams();
 if(cid)lookup.set('customer_id',cid);
 if(canManage){
  lookup.set('queue',queue);lookup.set('skip',String(page*50));lookup.set('limit','50');
  if(q.trim())lookup.set('q',q.trim());
 }
 const endpoint=(canManage?'/ai/knowledge':'/knowledge')+(lookup.toString()?'?'+lookup:'');
 useResourceEffect(()=>{
  let active=true;setRows([]);setFailure(null);setLoading(true);
  const timer=window.setTimeout(()=>api<any[]>(endpoint).then(r=>{if(active)setRows(r);})
   .catch(e=>{if(active)setFailure(e);}).finally(()=>{if(active)setLoading(false);}),endpoint.includes('q=')?220:0);
  return()=>{active=false;window.clearTimeout(timer);};
 },[endpoint,version]);
 useResourceEffect(()=>{api('/ai/customers').then(setCustomers).catch(setFailure);},[]);
 const text=(r:any,key:string)=>r.translations?.[language]?.[key]||(r.language===language?r[key]:'')||r[key]||'';
 const startEdit=(r:any)=>{setEditing({...emptyArticle,...r,translations:r.translations||{},content:r.content||r.body||''});setEditLang(r.language||language);setFailure(null);};
 const editText=(key:string)=>editLang===editing?.language?editing?.[key]||'':editing?.translations?.[editLang]?.[key]||'';
 const setText=(key:string,value:string)=>{if(editLang===editing.language)setEditing({...editing,[key]:value});else setEditing({...editing,translations:{...editing.translations,[editLang]:{...editing.translations[editLang],[key]:value}}});};
 const choosePrimary=(lang:string)=>{
  if(lang===editing.language)return;
  const old=Object.fromEntries(textFields.map(k=>[k,editing[k]||'']));const next=editing.translations?.[lang]||{};
  setEditing({...editing,...Object.fromEntries(textFields.map(k=>[k,next[k]||''])),language:lang,translations:{...editing.translations,[editing.language]:old}});setEditLang(lang);
 };
 const reviewStart=(r:any,action:string)=>{setReview({...r,action});setReason('');setAck(false);setFailure(null);};
 const toggleWebsite=async(r:any,visible:boolean)=>{if(busy||!await edit.ask(visible?'publish':'withdraw',text(r,'title'),r.revision))return;setBusy(true);setFailure(null);try{await api('/ai/knowledge/'+r.id+'/website','PUT',{visible,revision:r.revision,reason:edit.note('Website visibility changed from the unified Knowledge Base',visible?'show on website':'hide from website','knowledge article',r.revision)});load();toast.success(t('saved'));}catch(e){setFailure(e);error(e);}finally{setBusy(false);}};
 return <>
  {edit.dialog}<PageHeading title={t('knowledge')} subtitle={t('knowledge_unified_subtitle')} action={<div className="knowledge-page-actions"><Link className="btn secondary" data-testid="knowledge-open-ai-assistant" to={portal?'/portal/assistant':AI_ADMIN_ROOT}><BrainCircuit size={16}/>{t('ai_assistant')}</Link>{canManage&&<Button data-testid="ai-knowledge-create" onClick={()=>startEdit({...emptyArticle,language})}><Plus size={17}/>{t('new_article')}</Button>}</div>}/>
  <InlineError error={!editing&&!review?failure:null} id="ai-knowledge-error"/>
  {canManage&&<nav className="knowledge-queues" aria-label={language==='el'?'Έλεγχος άρθρων':'Article review'}>
   {queues.map(([key,en,el])=><button type="button" key={key} aria-pressed={queue===key} data-testid={'knowledge-filter-'+key}
    onClick={()=>{const next=new URLSearchParams(params);if(key==='all')next.delete('review');else next.set('review',key);setPage(0);setParams(next);}}>
    {language==='el'?el:en}
   </button>)}
  </nav>}
  {due&&<Notice>{language==='el'?'Δημόσια άρθρα χωρίς πρόσφατη έγκριση (180 ημέρες)':'Public articles without a recent approval (180 days)'} · <Link to="/workspace/knowledge">{language==='el'?'Προβολή όλων':'Show all'}</Link></Notice>}
  {canManage&&<Notice>{t('knowledge_review_note')}</Notice>}
  <div className="ai-library-toolbar"><SearchInput value={q} onChange={value=>{setPage(0);setQ(value.slice(0,100));}} placeholder={t('search')}/><select data-testid="ai-knowledge-customer" value={cid} onChange={e=>{setPage(0);setCid(e.target.value);}} aria-label={t('customer')}><option value="" label={t('ai_scope_customer')}/>{customers.map(c=><option key={c.id} value={c.id} label={c.business_name||c.name}/>)}</select></div>
  {loading?<p role="status">{language==='el'?'Φόρτωση…':'Loading…'}</p>:rows.length?<div className="ai-library-grid">{rows.filter(r=>canManage||(text(r,'title')+' '+r.category+' '+(r.tags||[]).join(' ')).toLowerCase().includes(q.toLowerCase())).map(r=><article className="ai-library-card" key={r.id} data-testid={`ai-article-${r.id}`}>
   <div><BookOpen size={22}/><Badge value={r.ai_ready?'approved':'draft'}/></div><span>{r.category} · {r.language.toUpperCase()}</span>{r.resolution_origin&&<small className="ai-correction-draft">{language==='el'?'Λύση υποστήριξης · ανεξάρτητος έλεγχος':'Support resolution · independent review'}</small>}{r.correction_origin&&r.status!=='published'&&<small className="ai-correction-draft" data-testid={`ai-correction-article-${r.id}`}>{t('ai_correction_draft')}</small>}<h2>{text(r,'title')}</h2><p>{text(r,'content').slice(0,200)}</p>
   {r.has_draft_changes&&<span className="knowledge-draft-note">{t('knowledge_draft_changes')}</span>}
   <div className="ai-article-scope"><ShieldCheck size={13}/>{t('ai_scope_'+r.visibility)}</div>{r.ai_ready&&<small className="knowledge-ai-ready" data-testid={`knowledge-ai-eligible-${r.id}`}>{t('knowledge_ai_eligible')}</small>}
   <div className="knowledge-website-row">{canPublish?<label><input data-testid={`knowledge-website-toggle-${r.id}`} type="checkbox" checked={!!r.website_visible} disabled={busy||!r.ai_ready||!r.public_eligible} onChange={e=>toggleWebsite(r,e.target.checked)}/><span>{t('knowledge_website_visible')}</span></label>:<span><Globe2 size={14}/>{t(r.website_visible?'knowledge_website_visible':'knowledge_website_hidden')}</span>}</div>
   <footer>{canManage?<Button variant="secondary small" data-testid={`ai-article-edit-${r.id}`} onClick={()=>startEdit(r)}><Pencil size={14}/>{t('edit')}</Button>:<Button variant="secondary small" data-testid={`knowledge-read-${r.id}`} onClick={()=>setReading(r)}><Eye size={14}/>{t('view')}</Button>}{canManage&&canApprove&&r.ai_ready&&r.status==='published'&&<button className="text-link" data-testid={'knowledge-recheck-'+r.id} onClick={()=>reviewStart(r,'approve')}>{language==='el'?'Επανέγκριση':'Review again'}</button>}{canManage&&canApprove&&r.has_draft_changes&&<button className="text-link" onClick={()=>reviewStart(r,'withdraw')}>{t('withdraw')}</button>}{canManage&&canApprove&&<button className="text-link" data-testid={`ai-article-review-${r.id}`} onClick={()=>reviewStart(r,r.ai_ready&&r.status==='published'?'withdraw':'approve')}>{t(r.ai_ready&&r.status==='published'?'withdraw':'knowledge_approve')}<ArrowRight size={14}/></button>}</footer>
  </article>)}</div>:<Empty/>}
  {canManage&&(page>0||rows.length===50)&&<div className="knowledge-queues">
   <Button variant="secondary small" disabled={loading||!page} onClick={()=>setPage(value=>value-1)}>{language==='el'?'Προηγούμενη':'Previous'}</Button>
   <span>{language==='el'?'Σελίδα':'Page'} {page+1}</span>
   <Button variant="secondary small" disabled={loading||rows.length<50} onClick={()=>setPage(value=>value+1)}>{language==='el'?'Επόμενη':'Next'}</Button>
  </div>}
  <Modal open={!!editing} onClose={()=>setEditing(null)} title={t(editing?.id?'edit':'new_article')} description={t('knowledge_review_note')}>
   <InlineError error={failure} id="ai-article-edit-error"/>{editing?.correction_origin&&<Notice>{t('ai_correction_draft')}: {editing.correction_origin.reason} · {(editing.correction_origin.source_ids||[]).length} {t('ai_sources')}</Notice>}{editing&&<form onSubmit={async e=>{e.preventDefault();if(busy||!await edit.ask('draft',text(editing,'title')||t('knowledge'),editing.id?editing.revision:undefined))return;setBusy(true);setFailure(null);try{const data=Object.fromEntries(Object.keys(emptyArticle).map(k=>[k,editing[k]]));const r=await api('/ai/knowledge'+(editing.id?'/'+editing.id:''),editing.id?'PUT':'POST',data);setEditing(null);if(r.customer_id&&r.customer_id!==cid)setCid(r.customer_id);else load();toast.success(t('save_draft'));}catch(e){setFailure(e);}finally{setBusy(false);}}}>
    <div className="knowledge-editor-language"><div className="segment">{['en','el'].map(l=><button type="button" key={l} data-testid={`knowledge-edit-language-${l}`} className={editLang===l?'active':''} onClick={()=>setEditLang(l)}>{l==='en'?'English':'Ελληνικά'}</button>)}</div><Field label={t('preferred_language')}><select data-testid="ai-article-language" value={editing.language} onChange={e=>choosePrimary(e.target.value)}><option value="en" label="English"/><option value="el" label="Ελληνικά"/></select></Field></div>
    <Field label={t('title')}><input data-testid="ai-article-title" minLength={3} maxLength={200} value={editText('title')} onChange={e=>setText('title',e.target.value)}/></Field>
    <Field label={t('body')}><textarea data-testid="ai-article-content" rows={9} minLength={10} maxLength={20000} value={editText('content')} onChange={e=>setText('content',e.target.value)}/></Field>
    <div className="form-grid"><Field label={t('category')}><input data-testid="ai-article-category" required minLength={2} maxLength={100} value={editing.category} onChange={e=>setEditing({...editing,category:e.target.value})}/></Field><Field label="Tags"><input data-testid="ai-article-tags" value={editing.tags.join(', ')} onChange={e=>setEditing({...editing,tags:e.target.value.split(',').map(x=>x.trim()).filter(Boolean).slice(0,20)})}/></Field></div>
    <Field label={t('ai_visibility')}><select data-testid="ai-article-scope" value={editing.visibility} onChange={e=>setEditing({...editing,visibility:e.target.value,customer_id:null})}><option value="customer" label={t('ai_scope_customer')}/>{user.permissions.includes('ai.knowledge.internal')&&<option value="internal" label={t('ai_scope_internal')}/>}<option value="customer_specific" label={t('ai_scope_customer_specific')}/></select></Field>
    {editing.visibility==='customer_specific'&&<Field label={t('customer')}><select data-testid="ai-article-target-customer" required value={editing.customer_id||''} onChange={e=>setEditing({...editing,customer_id:e.target.value})}><option value="" label="—"/>{customers.map(c=><option key={c.id} value={c.id} label={c.business_name||c.name}/>)}</select></Field>}
    <details className="knowledge-web-details"><summary>{t('knowledge_website_settings')}</summary><Notice>{t('knowledge_website_rule')}</Notice><Field label={t('slug')}><div className="slug-field"><span>/knowledge/</span><input data-testid="knowledge-slug" value={editing.slug} onChange={e=>setEditing({...editing,slug:e.target.value.toLowerCase().replace(/[^a-z0-9-]/g,'-')})}/></div></Field><Field label={t('description')}><textarea data-testid="knowledge-description" rows={2} maxLength={1000} value={editText('description')} onChange={e=>setText('description',e.target.value)}/></Field><Field label={t('image')}><input data-testid="knowledge-image" value={editing.image} onChange={e=>setEditing({...editing,image:e.target.value})}/></Field><Field label="Alt text"><input data-testid="knowledge-alt" value={editText('alt')} onChange={e=>setText('alt',e.target.value)}/></Field><Field label={t('seo_title')}><input data-testid="knowledge-seo-title" value={editText('seo_title')} onChange={e=>setText('seo_title',e.target.value)}/></Field><Field label={t('seo_description')}><textarea data-testid="knowledge-seo-description" rows={2} value={editText('seo_description')} onChange={e=>setText('seo_description',e.target.value)}/></Field><Field label={t('source')}><input data-testid="knowledge-source-url" value={editing.source_url} onChange={e=>setEditing({...editing,source_url:e.target.value})}/></Field><label className="checkbox-label"><input data-testid="knowledge-noindex" type="checkbox" checked={editing.noindex} onChange={e=>setEditing({...editing,noindex:e.target.checked})}/>Noindex</label></details>
    <div className="form-actions"><Button variant="secondary" type="button" data-testid="ai-article-cancel" onClick={()=>setEditing(null)}>{t('cancel')}</Button><Button data-testid="ai-article-save" disabled={busy}>{t('save_draft')}<Check size={15}/></Button></div>
   </form>}
  </Modal>
  <Modal open={!!review} onClose={()=>setReview(null)} title={t(review?.action==='withdraw'?'withdraw':'knowledge_approve')}>
   <InlineError error={failure} id="ai-review-error"/>{review&&<form onSubmit={async e=>{e.preventDefault();setBusy(true);setFailure(null);try{await api('/ai/knowledge/'+review.id+'/approval','POST',{revision:review.revision,reviewed_and_redacted:ack,reason:edit.note(reason,review.action,'knowledge article',review.revision),action:review.action});setReview(null);load();toast.success(t('saved'));}catch(e){setFailure(e);}finally{setBusy(false);}}}><h3>{text(review.action==='withdraw'&&review.approved_snapshot?review.approved_snapshot:review,'title')}</h3><p className="ai-review-scope">{t('ai_scope_'+review.visibility)}</p><KnowledgeReview article={review} userId={user.id} language={language} customer={review.customer_id?(customers.find(c=>c.id===review.customer_id)?.business_name||customers.find(c=>c.id===review.customer_id)?.name||review.customer_id):undefined}/>{review.action==='approve'&&<label className="checkbox-label"><input data-testid="ai-review-redaction" type="checkbox" required checked={ack} onChange={e=>setAck(e.target.checked)}/>{t('ai_redaction_ack')}</label>}{!edit.quick&&<Field label={t('reason')}><textarea data-testid="ai-review-reason" required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></Field>}<div className="form-actions"><Button variant="secondary" type="button" data-testid="ai-review-cancel" onClick={()=>setReview(null)}>{t('cancel')}</Button><Button data-testid="ai-review-confirm" disabled={busy||review.action==='approve'&&(!ack||needsAnotherReviewer(review,user.id))}>{t('continue')}<Check size={15}/></Button></div></form>}
  </Modal>
  <Modal open={!!reading} onClose={()=>setReading(null)} title={reading?text(reading,'title'):t('knowledge')}><div className="article-body" data-testid="knowledge-article-body">{reading?text(reading,'content'):''}</div></Modal>
 </>;
}
