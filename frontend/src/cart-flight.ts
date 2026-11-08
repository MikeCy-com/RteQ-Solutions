/* A brief, real product-image-to-cart transition following a successful local cart update.
   Pure UI feedback: it does not represent a checkout, payment or stock confirmation. */
export function animateProductToCart(button:HTMLElement){
 if(typeof window==='undefined'||typeof document==='undefined')return;
 if(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)return;
 const candidates=[...document.querySelectorAll<HTMLElement>('[data-cart-dropzone]'),
                    ...document.querySelectorAll<HTMLElement>('.shop-cart-link')];
 const target=candidates.find(node=>{
  const box=node.getBoundingClientRect();
  return box.width>0&&box.height>0&&box.right>0&&box.bottom>0&&
   box.left<window.innerWidth&&box.top<window.innerHeight&&
   window.getComputedStyle(node).visibility!=='hidden'&&window.getComputedStyle(node).display!=='none';
 });
 if(!target||typeof target.animate!=='function')return;
 const image=button.closest('.shop-product-card,.product-studio,.product-studio-main,.product-detail-page')
   ?.querySelector<HTMLImageElement>('img');
 const start=(image||button).getBoundingClientRect();
 const end=target.getBoundingClientRect();
 if(start.width<=0||end.width<=0||typeof window.scrollX!=='number')return;
 const size=64;
 const left=start.left+start.width/2-size/2;
 const top=start.top+start.height/2-size/2;
 const shiftX=end.left+end.width/2-(left+size/2);
 const shiftY=end.top+end.height/2-(top+size/2);
 const ghost=document.createElement('div');
 ghost.className='rteq-cart-flight';
 ghost.setAttribute('aria-hidden','true');
 ghost.style.left=left+'px';ghost.style.top=top+'px';
 if(image&&image.currentSrc||image?.src){
  const thumb=document.createElement('img');thumb.src=image?.currentSrc||image?.src||'';
  thumb.alt='';thumb.draggable=false;ghost.appendChild(thumb);
 }else{
  ghost.textContent='+1';ghost.classList.add('rteq-cart-flight-count');
 }
 document.body.appendChild(ghost);
 if(typeof ghost.animate!=='function'){ghost.remove();return;}
 const animation=ghost.animate([
  {transform:'translate3d(0,0,0) scale(1)',opacity:1,offset:0},
  {transform:'translate3d('+shiftX*.35+'px,'+(shiftY*.15-85)+'px,0) scale(.97)',opacity:1,offset:.38},
  {transform:'translate3d('+shiftX+'px,'+shiftY+'px,0) scale(.25)',opacity:.1,offset:1}
 ],{duration:790,easing:'cubic-bezier(.28,.78,.24,1)'});
 const finish=()=>{ghost.remove();target.classList.remove('rteq-cart-received');void target.offsetWidth;target.classList.add('rteq-cart-received');window.setTimeout(()=>target.classList.remove('rteq-cart-received'),750);};
 animation.addEventListener('finish',finish,{once:true});
 animation.addEventListener('cancel',()=>ghost.remove(),{once:true});
 window.setTimeout(()=>ghost.remove(),1100);
}
