import {animateProductToCart} from './cart-flight';

const box=(left,top,width=75,height=75)=>({
 left,top,width,height,right:left+width,bottom:top+height,x:left,y:top,toJSON:()=>({})
});

describe('RTEQ fly-to-cart visual feedback',()=>{
 let previousMatchMedia,previousAnimate;
 beforeEach(()=>{
  previousMatchMedia=window.matchMedia;
  previousAnimate=HTMLElement.prototype.animate;
  document.body.innerHTML='';
  Object.defineProperty(window,'matchMedia',{configurable:true,writable:true,
   value:jest.fn().mockReturnValue({matches:false})});
 });
 afterEach(()=>{
  document.body.innerHTML='';
  Object.defineProperty(window,'matchMedia',{configurable:true,writable:true,value:previousMatchMedia});
  HTMLElement.prototype.animate=previousAnimate;
 });
 it('never performs motion if visitor requested reduced motion',()=>{
  window.matchMedia.mockReturnValue({matches:true});
  document.body.innerHTML='<button id="add">Add</button>';
  expect(()=>animateProductToCart(document.getElementById('add'))).not.toThrow();
  expect(document.querySelector('.rteq-cart-flight')).toBeNull();
 });
 it('flies the product image to an onscreen cart destination',()=>{
  document.body.innerHTML='<article class="shop-product-card"><img src="/brand/tool.png" alt=""><button id="add">Add</button></article><a data-cart-dropzone="true" id="cart" href="/cart">Cart</a>';
  const image=document.querySelector('img'),cart=document.getElementById('cart');
  image.getBoundingClientRect=()=>box(90,230,180,150);
  cart.getBoundingClientRect=()=>box(720,18,48,48);
  let finish=()=>{};
  HTMLElement.prototype.animate=jest.fn(()=>({
   addEventListener:(kind,fn)=>{if(kind==='finish')finish=fn;}
  }));
  animateProductToCart(document.getElementById('add'));
  const ghost=document.querySelector('.rteq-cart-flight');
  expect(ghost).not.toBeNull();
  expect(ghost.querySelector('img')).not.toBeNull();
  finish();
  expect(document.querySelector('.rteq-cart-flight')).toBeNull();
  expect(cart.classList.contains('rteq-cart-received')).toBe(true);
 });
 it('does not animate toward hidden or offscreen menu destinations',()=>{
  document.body.innerHTML='<button id="add">Add</button><a id="cart" data-cart-dropzone="true">Cart</a>';
  document.getElementById('cart').getBoundingClientRect=()=>box(-220,10,40,40);
  HTMLElement.prototype.animate=jest.fn();
  animateProductToCart(document.getElementById('add'));
  expect(HTMLElement.prototype.animate).not.toHaveBeenCalled();
 });
});
