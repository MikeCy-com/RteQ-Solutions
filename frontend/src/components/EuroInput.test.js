import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import EuroInput,{decimalAmount,parseEuro} from './EuroInput';

test('decimal entry preserves exact provider units and rejects ambiguous amounts',()=>{
 expect(parseEuro('125,50')).toBe('12550');
 expect(parseEuro('0.01')).toBe('1');
 expect(parseEuro('19.9')).toBe('1990');
 expect(parseEuro('')).toBe('');
 for(const invalid of ['-2','1e3','1.999','1,234.50','Infinity','1 00'])expect(parseEuro(invalid)).toBeNull();
 for(const amount of [0,1,7,10,99,100,1999,12550,9999999999])expect(parseEuro(decimalAmount(amount))).toBe(String(amount));
});
test('existing prices render as euros and invalid precision blocks form submission',()=>{
 function Form(){
  const [amount,save]=React.useState('12550');
  return <form><EuroInput value={amount} onMinor={save}/><output>{amount}</output></form>;
 }
 const host=document.createElement('div'),root=createRoot(host);
 const previous=global.IS_REACT_ACT_ENVIRONMENT;
 global.IS_REACT_ACT_ENVIRONMENT=true;
 try{
  act(()=>root.render(<Form/>));
  const input=host.querySelector('input');
  const enter=value=>act(()=>{
   Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,value);
   input.dispatchEvent(new Event('input',{bubbles:true}));
  });
  expect(input.value).toBe('125.50');
  enter('4,05');
  expect(host.querySelector('output').textContent).toBe('405');
  enter('4,051');
  expect(input.checkValidity()).toBe(false);
  enter('0,1');
  act(()=>{input.dispatchEvent(new Event('focusout',{bubbles:true}));});
  expect(input.value).toBe('0.10');
  expect(input.checkValidity()).toBe(true);
 }finally{act(()=>root.unmount());global.IS_REACT_ACT_ENVIRONMENT=previous;}
});
