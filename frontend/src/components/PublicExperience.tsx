import React,{useEffect,useRef,useState} from 'react';
import {useLocation} from 'react-router-dom';
import {useApp} from '../context';
import './PublicExperience.css';

const REVEAL_SELECTORS=[
 '.ref-hero','.ref-featured','.ref-services','.ref-ecosystem','.ref-training',
 '.ref-insights','.ref-partners','.ref-article-grid>article','.v2-content-page>.library-grid',
 '.v2-content-page>.page-block','.page-sections-public>.page-block',
 '.shop-product-card','.product-info-card','.shop-hero','.shop-catalog-section',
 '.product-studio-main','.product-contents-grid','.product-info-card',
 '.services-landing-page>section','.public-expansion-page>section',
 '.public-expansion-page .service-benefit-grid>article',
 '.public-expansion-page .service-category-grid>*',
 '.public-expansion-page .capability-grid>article',
 '.public-expansion-page .training-theme-grid>article',
 '.public-expansion-page .event-card',
 '.v2-products-grid>article',
 '.library-grid>article','.event-card','.service-card','.shop-product-grid>article'
].join(',');

export default function PublicExperience(){
 const {language}=useApp(),location=useLocation();
 const [slow,setSlow]=useState(false),pending=useRef(new Set<number>()),timeout=useRef<ReturnType<typeof setTimeout>|null>(null);
 useEffect(()=>{
  const onActivity=(event:Event)=>{
   const detail=(event as CustomEvent<{id:number;state:'start'|'end'}>).detail;
   if(!detail||typeof detail.id!=='number')return;
   if(detail.state==='start')pending.current.add(detail.id);else pending.current.delete(detail.id);
   if(pending.current.size){
    if(!timeout.current)timeout.current=setTimeout(()=>{timeout.current=null;if(pending.current.size)setSlow(true);},650);
   }else{
    if(timeout.current){clearTimeout(timeout.current);timeout.current=null;}
    setSlow(false);
   }
  };
  document.addEventListener('rteq:network-activity',onActivity);
  return()=>{document.removeEventListener('rteq:network-activity',onActivity);if(timeout.current)clearTimeout(timeout.current);};
 },[]);
 useEffect(()=>{
  const root=document.getElementById('public-content');
  if(!root)return;
  const reduce=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if(reduce||!('IntersectionObserver' in window))return;
  const observed=new WeakSet<Element>();
  const observer=new IntersectionObserver(entries=>{
   for(const entry of entries)if(entry.isIntersecting){entry.target.classList.add('rteq-reveal-visible');observer.unobserve(entry.target);}
  },{threshold:0.015,rootMargin:'0px 0px 48px 0px'});
  let frame=0;
  const scan=()=>{
   frame=0;
   root.querySelectorAll<HTMLImageElement>('img[loading="lazy"]').forEach(image=>{
    if(image.dataset.rteqLoadTracked)return;
    image.dataset.rteqLoadTracked='true';
    const loaded=()=>image.classList.add('rteq-media-ready');
    if(image.complete)loaded();else{
     image.addEventListener('load',loaded,{once:true});
     image.addEventListener('error',loaded,{once:true});
    }
   });
   root.querySelectorAll<HTMLElement>(REVEAL_SELECTORS).forEach((node,index)=>{
    if(observed.has(node))return;
    observed.add(node);
    node.classList.add('rteq-reveal');
    node.style.setProperty('--rteq-reveal-delay',Math.min(index%5,4)*65+'ms');
    observer.observe(node);
   });
  };
  root.classList.add('rteq-motion-armed');
  const mutations=new MutationObserver(()=>{if(frame)return;frame=window.requestAnimationFrame(scan);});
  mutations.observe(root,{subtree:true,childList:true});
  scan();
  return()=>{mutations.disconnect();observer.disconnect();if(frame)cancelAnimationFrame(frame);root.classList.remove('rteq-motion-armed');root.querySelectorAll('.rteq-reveal').forEach(node=>{node.classList.remove('rteq-reveal','rteq-reveal-visible');(node as HTMLElement).style.removeProperty('--rteq-reveal-delay');});};
 },[location.pathname,location.search]);
 return <>
  {slow&&<div className="rteq-signal-toast" role="status" aria-live="polite" data-testid="rteq-signal-loading">
   <span className="rteq-signal-mark" aria-hidden="true"><span className="rteq-signal-node"/><span className="rteq-signal-path"><i/></span><span className="rteq-signal-node destination"/></span>
   <span className="rteq-signal-copy"><strong>{language==='el'?'ΣΥΝΔΕΣΗ RTEQ':'RTEQ CONNECT'}</strong><small>{language==='el'?'Φόρτωση δεδομένων…':'Retrieving data…'}</small></span>
   <span className="rteq-signal-pulse" aria-hidden="true"/>
  </div>}
 </>;
}
