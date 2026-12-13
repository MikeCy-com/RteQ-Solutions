import React,{useEffect,useState} from 'react';
import {CheckCircle2,AlertCircle,Info} from 'lucide-react';
import {useApp} from '../../context';
import {api} from '../../api';
import '../editor-tools.css';

const licensed=(p:any)=>['update_license','support_license','subscription'].includes(p.product_type);
const text=(v:any)=>typeof v==='string'&&!!v.trim();
const locales=['en','el'];
type Item={key:string;title:string;problem:string;required:boolean;tab:string};

export function publishingChecks(p:any,definitions?:any[],el=false,tools?:any[]){
 const t=(en:string,gr:string)=>el?gr:en;
 const items:Item[]=[];
 const add=(key:string,title:string,problem:string,required=true,tab='content')=>items.push({key,title,problem,required,tab});
 const missing=(ok:(lang:string)=>boolean)=>locales.filter(l=>!ok(l)).join(', ').toUpperCase();
 const both=missing(l=>text(p.title?.[l])&&(text(p.description?.[l])||text(p.body?.[l])));
 add('content',t('Product text','Κείμενο προϊόντος'),both?t('Add title and description','Προσθήκη τίτλου και περιγραφής')+' · '+both:'');
 add('category',t('Catalogue','Κατάλογος'),!p.product_type||p.product_type==='unclassified'?t('Choose a product type','Επιλέξτε τύπο'):
  !p.brand_id||!p.category_ids?.length?t('Choose a brand and category','Επιλέξτε μάρκα και κατηγορία'):'');
 if(p.purchase_mode==='purchase')add('price',t('Selling price','Τιμή πώλησης'),!p.variants?.length&&!(p.price_minor>0)?t('Set a price or use enquiry only','Ορίστε τιμή ή μόνο αίτημα'):'');
 if(p.product_type==='bundle')add('bundle',t('Bundle','Πακέτο'),!p.bundle_components?.length||p.purchase_mode!=='enquiry'?t('Add published components and use enquiry only','Προσθέστε δημοσιευμένα προϊόντα και επιλέξτε μόνο αίτημα'):'');
 if(licensed(p)){
  const ids:string[]=p.license_definition_ids||[];
  const selected=ids.map(id=>definitions?.find(d=>d.id===id)).filter(Boolean);
  const known=ids.length>0&&selected.length===ids.length;
  const mismatch=selected.some(d=>d.entitlement_kind==='support'&&p.product_type==='support_license'&&d.support_scope!==p.support_scope);
  const unavailable=!!ids.length&&!known;
  add('licence',t('Licence','Άδεια'),!ids.length?t('Link a licence definition','Συνδέστε ορισμό άδειας'):
   unavailable?t('Definition not verified. Check Shop → Licences.','Ελέγξτε τον ορισμό στο Κατάστημα → Άδειες.'):
   selected.some(d=>d.status!=='active')?t('Select active definitions','Επιλέξτε ενεργούς ορισμούς'):
   mismatch?t('Match the support scope','Αντιστοιχίστε την κάλυψη υποστήριξης'):'',!unavailable);
  const targets:string[]=p.eligible_tool_ids||[];
  const required=selected.filter(d=>d.requires_tool);
  const needsTool=required.length>0||p.product_type==='update_license'||(p.product_type==='support_license'&&['tool','both'].includes(p.support_scope));
  if(needsTool||targets.length){
   const unlinked=required.some(d=>!d.eligible_product_ids?.length);
   const incompatible=required.some(d=>targets.some(id=>!d.eligible_product_ids?.includes(id)));
   const absent=tools&&targets.some(id=>!tools.some(t=>t.id===id));
   add('tools',t('Compatible tools','Συμβατά εργαλεία'),unlinked?t('Add eligible catalogue products to the licence definition','Προσθέστε συμβατά προϊόντα στον ορισμό άδειας'):
    incompatible?t('Use tools permitted by every linked definition','Επιλέξτε εργαλεία που επιτρέπονται από όλους τους ορισμούς'):
    !targets.length?t('Select eligible customer tools on this product','Επιλέξτε συμβατά εργαλεία στο προϊόν'):
    absent?t('Check unavailable tool selections','Ελέγξτε μη διαθέσιμα εργαλεία'):
    !known?t('Verify against the linked definition','Ελέγξτε τον συνδεδεμένο ορισμό'):'',unlinked||incompatible||(needsTool&&!targets.length)||!!absent);
  }
 }
 const alt=missing(l=>text(p.alt?.[l]));
 add('image',t('Main photo','Κύρια εικόνα'),!text(p.image)?t('Add a main photo','Προσθέστε κύρια εικόνα'):
  alt?t('Add alt text','Προσθέστε περιγραφή εικόνας')+' · '+alt:'',!!text(p.image));
 const seo=missing(l=>text(p.seo_title?.[l])&&text(p.seo_description?.[l]));
 add('seo','SEO',seo?t('Complete SEO title and description','Συμπληρώστε τίτλο και περιγραφή SEO')+' · '+seo:
  p.noindex?t('Search indexing is off','Απενεργοποιημένη ευρετηρίαση'):'',false,'seo');
 return items;
}

export default function PublishingChecklist({product,definitions,tools,onTab}:{product:any;definitions?:any[];tools?:any[];onTab?:(tab:string)=>void}){
 const {user,language}=useApp();
 const el=language==='el';
 const canViewLicences=user.permissions.includes('shop.licenses.view');
 const locate=(item:Item,form:HTMLFormElement|null)=>{
  onTab?.(item.tab);
  const p=product;
  const lang=locales.find(l=>item.problem.includes(l.toUpperCase()))||'en';
  const fields:Record<string,string>={
   content:!text(p.title?.[lang])?'shop-product-title-'+lang:'shop-product-description-'+lang,
   category:p.product_type==='unclassified'?'shop-product-type':!p.brand_id?'shop-product-brand':'shop-product-category-ids',
   price:'shop-product-price',bundle:'shop-bundle-components',
   licence:'shop-product-license-definition-ids',tools:'shop-product-eligible-tool-ids',
   image:p.image?'shop-product-alt-'+lang:'shop-media-library-toggle',
   seo:p.noindex&&!item.problem.includes(' · ')?'shop-product-noindex':(!text(p.seo_title?.[lang])?'shop-seo-title-':'shop-seo-description-')+lang,
  };
  window.requestAnimationFrame(()=>{
   const field=form?.querySelector<HTMLElement>('[data-testid="'+fields[item.key]+'"]');
   field?.scrollIntoView?.({block:'center'});
   field?.focus({preventScroll:true});
  });
 };
 const checks=publishingChecks(product,definitions,el,tools);
 const issues=checks.filter(c=>c.problem);
 const required=issues.filter(c=>c.required).length;
 return <details className="editor-checklist" open={!onTab&&!!required} data-testid="publishing-checklist">
  <summary>{product.sku?product.sku+' · ':''}{el?'Έλεγχος δημοσίευσης':'Publishing checklist'} · {required} {el?'απαραίτητα':'required fixes'} · {issues.length-required} {el?'προτάσεις':'suggestions'}</summary>
  <ul>{checks.map(c=>{
   const Icon=!c.problem?CheckCircle2:c.required?AlertCircle:Info;
   return <li key={c.key} data-state={!c.problem?'pass':c.required?'required':'suggestion'}>
    <Icon size={16}/><div><strong>{c.title}</strong> · {c.problem||'OK'}</div>
    {onTab&&c.problem&&(c.key!=='licence'||canViewLicences)&&<button type="button" className="text-link" onClick={event=>locate(c,event.currentTarget.form)}>{c.tab==='seo'?'SEO':el?'Περιεχόμενο':'Content'}</button>}
   </li>;
  })}</ul>
  {licensed(product)&&canViewLicences&&<a href="/workspace/shop/licenses?tab=definitions" target="_blank" rel="noreferrer">{el?'Ορισμοί αδειών':'Manage licence definitions'} ↗</a>}
  <small>{el?'Ο τελικός έλεγχος γίνεται κατά τη δημοσίευση.':'The server performs final checks when you publish.'}</small>
 </details>;
}

export function PublishReview({products}:{products:any[]}){
 const {user}=useApp();
 const needs=products.some(licensed)&&user.permissions.includes('shop.licenses.view');
 const [definitions,setDefinitions]=useState<any[]>();
 useEffect(()=>{
  let active=true;
  if(needs)api('/shop/taxonomy/license-definitions').then(rows=>{if(active)setDefinitions(rows);}).catch(()=>{});
  return ()=>{active=false;};
 },[needs]);
 return <>{products.map(p=><PublishingChecklist key={p.id} product={p} definitions={definitions}/>)}</>;
}
