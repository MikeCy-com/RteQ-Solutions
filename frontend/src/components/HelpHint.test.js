import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import HelpHint from './HelpHint';
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();});
test('opens a compact accessible explanation when the exclamation hint is clicked',async()=>{
 await act(async()=>root.render(<HelpHint title="Net collected" content="Verified collected total including tax and shipping, less provider-confirmed refunds."/>));
 const trigger=container.querySelector('button');
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 await act(async()=>trigger.click());
 expect(trigger.getAttribute('aria-expanded')).toBe('true');
 expect(document.body.querySelector('[role="dialog"]').textContent).toContain('Net collected');
 expect(document.body.querySelector('[role="dialog"]').textContent).toContain('provider-confirmed refunds');
});
test('closes on Escape and restores focus to the trigger',async()=>{
 await act(async()=>root.render(<HelpHint title="Currency" content="Currencies are never added together."/>));
 const trigger=container.querySelector('button');
 await act(async()=>trigger.click());
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})));
 expect(document.body.querySelector('[role="dialog"]')).toBeNull();
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 expect(document.activeElement).toBe(trigger);
});
test('closes when the user clicks outside the hint',async()=>{
 await act(async()=>root.render(<><HelpHint title="Currency" content="Currencies are never added together."/><button data-testid="outside">Outside</button></>));
 await act(async()=>container.querySelector('.rteq-help-hint-trigger').click());
 await act(async()=>container.querySelector('[data-testid="outside"]').dispatchEvent(new Event('pointerdown',{bubbles:true})));
 expect(document.body.querySelector('[role="dialog"]')).toBeNull();
});
test('does not render a hint when no explanation is provided',async()=>{
 await act(async()=>root.render(<HelpHint title="Unknown" content=""/>));
 expect(container.querySelector('.rteq-help-hint')).toBeNull();
});

test('focuses the explanation and returns focus after its close button',async()=>{
 await act(async()=>root.render(<HelpHint title="Currency" content="Currencies are never added together."/>));
 const trigger=container.querySelector('button');
 await act(async()=>trigger.click());
 const panel=document.body.querySelector('[role="dialog"]');
 expect(document.activeElement).toBe(panel);
 expect(document.getElementById(panel.getAttribute('aria-describedby')).textContent).toContain('Currencies');
 await act(async()=>panel.querySelector('button').click());
 expect(document.body.querySelector('[role="dialog"]')).toBeNull();
 expect(document.activeElement).toBe(trigger);
});
