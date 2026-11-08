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
 const [slow,setSlow]=useState(false),[slowConnection,setSlowConnection]=useState(false);
 const pending=useRef(new Set<number>());
 const timeout=useRef<ReturnType<typeof setTimeout>|null>(null),warningTimeout=useRef<ReturnType<typeof setTimeout>|null>(null);
 useEffect(()=>{
  const onActivity=(event:Event)=>{
   const detail=(event as CustomEvent<{id:number;state:'start'|'end'}>).detail;
   if(!detail||typeof detail.id!=='number')return;
   if(detail.state==='start')pending.current.add(detail.id);else pending.current.delete(detail.id);
   if(pending.current.size){
    // A short pending request does not need an overlay. Never simulate progress.
    if(!timeout.current)timeout.current=setTimeout(()=>{timeout.current=null;if(pending.current.size)setSlow(true);},650);
    if(!warningTimeout.current)warningTimeout.current=setTimeout(()=>{warningTimeout.current=null;if(pending.current.size)setSlowConnection(true);},3000);
   }else{
    if(timeout.current){clearTimeout(timeout.current);timeout.current=null;}
    if(warningTimeout.current){clearTimeout(warningTimeout.current);warningTimeout.current=null;}
    setSlow(false);
    setSlowConnection(false);
   }
  };
  document.addEventListener('rteq:network-activity',onActivity);
  return()=>{document.removeEventListener('rteq:network-activity',onActivity);
   if(timeout.current)clearTimeout(timeout.current);
   if(warningTimeout.current)clearTimeout(warningTimeout.current);
  };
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
  {slow&&<div className="rteq-signal-toast" role="status" aria-live="polite" aria-atomic="true" data-testid="rteq-signal-loading">
   <div className="rteq-signal-card">
    <div className="rteq-signal-topline"><span className="rteq-signal-live-dot" aria-hidden="true"/><span>RTEQ · {language==='el'?'ΔΙΚΤΥΟ ΔΕΔΟΜΕΝΩΝ':'DATA NETWORK'}</span><span className="rteq-signal-live-label">LIVE</span></div>
    <div className="rteq-signal-mark" aria-hidden="true">
     <span className="rteq-signal-node source"><svg viewBox="0 0 48 48" fill="none"><rect x="10" y="10" width="28" height="12" rx="3"/><rect x="10" y="26" width="28" height="12" rx="3"/><circle cx="16" cy="16" r="1.7"/><circle cx="16" cy="32" r="1.7"/><path d="M23 16h10M23 32h10"/></svg><small>RTEQ</small></span>
     <span className="rteq-signal-path"><span className="rteq-signal-track"/><span className="rteq-signal-packet first"/><span className="rteq-signal-packet second"/><span className="rteq-signal-packet third"/><span className="rteq-signal-hub"/></span>
     <span className="rteq-signal-node destination"><svg viewBox="0 0 48 48" fill="none"><circle cx="24" cy="24" r="15"/><path d="M9 24h30M24 9c-8 8-8 22 0 30M24 9c8 8 8 22 0 30M13 15h22M13 33h22"/></svg><small>{language==='el'?'ΕΣΕΙΣ':'YOU'}</small></span>
    </div>
    <div className="rteq-signal-copy"><strong>{language==='el'?'Ανάκτηση δεδομένων…':'Retrieving data…'}</strong><small>{language==='el'?'Σύνδεση με τις υπηρεσίες RTEQ':'Connecting to RTEQ services'}</small></div>
    <div className="rteq-signal-progress" aria-hidden="true"><span/></div>
    {slowConnection&&<p className="rteq-signal-notice" data-testid="rteq-signal-slow-notice">{language==='el'?'Η σύνδεσή σας είναι αργή. Συνεχίζουμε την προσπάθεια…':'Your connection is slow. Still trying…'}</p>}
   </div>
  </div>}
 </>;
}
