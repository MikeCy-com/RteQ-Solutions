import React from 'react';
import './knowledge-review.css';

export const queues=[
 ['all','All articles','Όλα τα άρθρα'],['pending','Awaiting approval','Προς έγκριση'],
 ['changes','Updated drafts','Αλλαγές σε άρθρα'],['resolutions','Support resolutions','Λύσεις υποστήριξης'],
 ['due','Review due','Χρειάζονται επανέλεγχο']
];
const fields=[
 ['title','Title','Τίτλος'],['content','Article','Άρθρο'],['description','Description','Περιγραφή'],
 ['alt','Image description','Περιγραφή εικόνας'],['seo_title','SEO title','Τίτλος SEO'],['seo_description','SEO description','Περιγραφή SEO']
];
const details=[
 ['category','Category','Κατηγορία'],['tags','Tags','Ετικέτες'],['slug','URL slug','Διεύθυνση'],
 ['source_url','Source','Πηγή'],['image','Image','Εικόνα'],['noindex','Exclude from search engines','Εξαίρεση από ευρετήρια'],
 ['order','Display order','Σειρά εμφάνισης'],['language','Primary language','Κύρια γλώσσα']
];
export function needsAnotherReviewer(article:any,id:string){
 return Boolean(article?.resolution_origin&&id&&(article.created_by===id||article.resolution_editor===id));
}
function value(row:any,field:string,lang?:string){
 const source=lang&&lang!==row?.language?row?.translations?.[lang]:row;
 const raw=source?.[field];
 return Array.isArray(raw)?raw.join(', '):String(raw??'');
}
export function KnowledgeReview({article,userId,language,customer}:{article:any;userId:string;language:string;customer?:string}){
 const el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const approved=article.ai_ready?(article.approved_snapshot||article):null;
 const withdraw=article.action==='withdraw';
 const compare=Boolean(approved&&!withdraw&&article.has_draft_changes);
 const next=withdraw?approved:article;
 const render=(spec:string[],lang?:string)=>{
  const [field,en,gr]=spec;
  const before=value(approved,field,lang),after=value(next,field,lang);
  const changed=compare&&before!==after;
  if(!after&&(!compare||!before)&&field!=='content'&&field!=='title')return null;
  return <div key={field} className={changed?'review-field changed':'review-field'}>
   <dt>{t(en,gr)}{changed&&<em>{t('Changed','Αλλαγή')}</em>}</dt>
   <dd>{compare&&<div><small>{t('Approved','Εγκεκριμένο')}</small>{before||'—'}</div>}
   <div>{compare&&<small>{t('Draft','Προσχέδιο')}</small>}{after||'—'}</div></dd>
  </div>;
 };
 return <section className="knowledge-comparison" data-testid="knowledge-comparison">
  <p>{t('Revision','Έκδοση')} {article.revision}
   {customer&&<> · {customer}</>}
   {article.ai_approval?.approved_at&&<> · {t('Last approval','Τελευταία έγκριση')} {article.ai_approval.approved_at.slice(0,10)}</>}
  </p>
  {article.website_visible&&<p role="status">{withdraw?t('Withdrawal removes this article from the website and AI answers.','Η απόσυρση αφαιρεί το άρθρο από τον ιστότοπο και τις απαντήσεις AI.'):
   compare?t('Approval also replaces the public website version.','Η έγκριση αντικαθιστά και τη δημόσια έκδοση.'):t('This article is public.','Το άρθρο είναι δημόσιο.')}</p>}
  {!withdraw&&needsAnotherReviewer(article,userId)&&<p role="alert">{t('Another reviewer must approve this support resolution.','Απαιτείται έγκριση της λύσης από άλλον χρήστη.')}</p>}
  {['en','el'].map(lang=>{
   const complete=value(next,'title',lang).trim().length>=3&&value(next,'content',lang).trim().length>=10&&
    (!next?.image||Boolean(value(next,'alt',lang).trim()));
   return <section key={lang}>
    <h4>{lang==='en'?'English':'Ελληνικά'}</h4>
    {!complete&&<small>{t('Incomplete for website publication','Ελλιπές για δημοσίευση στον ιστότοπο')}</small>}
    <dl>{fields.map(field=>render(field,lang))}</dl>
   </section>;
  })}
  <h4>{t('Article details','Στοιχεία άρθρου')}</h4>
  <dl>{details.map(field=>render(field))}</dl>
 </section>;
}
