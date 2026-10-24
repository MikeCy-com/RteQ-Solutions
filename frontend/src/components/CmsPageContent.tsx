import React from 'react';
import {ArrowRight,ArrowUpRight,Building2,Mail,MapPin,Phone} from 'lucide-react';
import {useApp} from '../context';
import {PublicLink} from '../public-links';
import '../page-sections-public.css';

export function PageSectionsView({sections,local}:{sections:any[];local:(value:any)=>string}){
 return <div className="page-sections-public" data-testid="page-sections-public">{sections.map((section:any)=><section key={section.id} data-testid={`public-page-section-${section.id}`} className={`page-block page-block-${section.kind}`}><h2>{local(section.title)}</h2>{section.kind==='image'&&section.image&&<img className="page-block-image" src={section.image} alt={local(section.alt)}/>}{['text','image','call_to_action'].includes(section.kind)&&<p className="page-block-copy">{local(section.body)}</p>}{section.kind==='feature_grid'&&<div className="page-block-grid">{(section.features||[]).map((feature:any,index:number)=><article key={index}><h3>{local(feature.title)}</h3><p>{local(feature.description)}</p></article>)}</div>}{section.kind==='faq'&&<div className="page-block-faq">{(section.items||[]).map((item:any,index:number)=><details key={index}><summary>{local(item.question)}</summary><p>{local(item.answer)}</p></details>)}</div>}{section.kind==='call_to_action'&&section.link&&<div className="page-block-action">{/^https:\/\//i.test(section.link)?<a className="ref-button dark" href={section.link} target="_blank" rel="noopener noreferrer">{local(section.button)}<ArrowRight size={16}/></a>:<PublicLink className="ref-button dark" to={section.link}>{local(section.button)}<ArrowRight size={16}/></PublicLink>}</div>}</section>)}</div>;
}

export function StaticPageContent({pageId}:{pageId:string}){
 const{config,local,language}=useApp();const page=config.composition?.static_pages?.[pageId];
 if(!page)return null;
 const title=local(page.title),description=local(page.description),sections=page.sections||[];
 if(!title&&!description&&!sections.length)return null;
 return <section className="static-page-custom-content" data-testid={`static-page-content-${pageId}`}><span className="ref-eyebrow">{language==='el'?'ΠΕΡΙΣΣΟΤΕΡΕΣ ΠΛΗΡΟΦΟΡΙΕΣ':'MORE INFORMATION'}</span>{title&&<h2>{title}</h2>}{description&&<p>{description}</p>}{sections.length>0&&<PageSectionsView sections={sections} local={local}/>}</section>;
}

export function ContactDetails(){
 const{config,local,language}=useApp();const page=config.composition?.static_pages?.contact;const configured=page?.contact_methods||[];const defaults=config.composition?.contact||{};
 const methods=configured.length?configured:[
  ...(defaults.phone?[{kind:'phone',label:{en:'Phone',el:'Τηλέφωνο'},value:defaults.phone}]:[]),
  ...(defaults.email?[{kind:'email',label:{en:'Email',el:'Email'},value:defaults.email}]:[]),
  ...(local(defaults.address)?[{kind:'address',label:{en:'Address',el:'Διεύθυνση'},value:defaults.address}]:[]),
 ];
 if(!methods.length)return null;
 const labels:any={phone:language==='el'?'Τηλέφωνο':'Phone',email:'Email',address:language==='el'?'Διεύθυνση':'Address',link:language==='el'?'Σύνδεσμος':'Link',other:language==='el'?'Πληροφορίες':'Information'};
 return <section className="contact-details" data-testid="contact-details"><h2>{language==='el'?'Στοιχεία επικοινωνίας':'Contact information'}</h2><div>{methods.map((method:any,index:number)=>{
  const kind=method.kind||'other',value=local(method.value),label=local(method.label)||labels[kind],details=local(method.details),link=method.url||'';
  if(!value&&!details&&!link&&!label)return null;
  const Icon=kind==='phone'?Phone:kind==='email'?Mail:kind==='address'?MapPin:kind==='link'?ArrowUpRight:Building2;
  const content=<>{value&&<strong>{value}</strong>}{details&&<small>{details}</small>}</>;
  return <article key={`${kind}-${index}`} data-testid={`contact-detail-${kind}-${index}`}><Icon size={18}/><div><span>{label}</span>{kind==='phone'&&value?<a href={`tel:${value.replace(/[^+\d]/g,'')}`}>{content}</a>:kind==='email'&&value?<a href={`mailto:${value}`}>{content}</a>:kind==='link'&&link?(link.startsWith('/')?<PublicLink to={link}>{content}</PublicLink>:<a href={link} target="_blank" rel="noopener noreferrer">{content}</a>):content}</div></article>;
 })}</div></section>;
}
