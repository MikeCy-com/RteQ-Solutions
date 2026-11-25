import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FileProcessingVisual from './FileProcessingVisual';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
async function render(stage){
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileProcessingVisual stage={stage} orderNo="FS-2026-041" language="en"/>));
 return {container,root};
}
async function dispose(view){
 await act(async()=>view.root.unmount());view.container.remove();
}

test('processing engine has four real workflow stages with no fake completion percentage',async()=>{
 const view=await render('processing');
 const panel=view.container.querySelector('[data-testid="rteq-file-engine"]');
 expect(panel.dataset.stage).toBe('processing');
 expect(view.container.textContent).toContain('TECHNICAL PROCESSING');
 expect(view.container.textContent).toContain('Your file is in technical processing');
 expect(view.container.textContent).toContain('not a completion percentage');
 expect(view.container.textContent.toLowerCase()).not.toContain('winols');
 expect(panel.querySelectorAll('.rteq-file-engine-node')).toHaveLength(4);
 expect(panel.classList.contains('is-paused')).toBe(false);
 await dispose(view);
});

test('a reopened free revision uses active processing, not a completed or idle visualization',async()=>{
 const view=await render('revision_processing');
 const panel=view.container.querySelector('[data-testid="rteq-file-engine"]');
 expect(panel.classList.contains('is-paused')).toBe(false);
 expect(panel.classList.contains('is-done')).toBe(false);
 expect(view.container.textContent).toContain('Your free file revision is being processed');
 await dispose(view);
});

test('completed orders stop moving and clearly say closed',async()=>{
 const view=await render('ready');
 const panel=view.container.querySelector('[data-testid="rteq-file-engine"]');
 expect(panel.classList.contains('is-done')).toBe(true);
 expect(view.container.textContent).toContain('Order completed and closed');
 await dispose(view);
});

test('on-hold orders do not simulate continuous processing',async()=>{
 const view=await render('additional_review');
 expect(view.container.querySelector('[data-testid="rteq-file-engine"]').classList.contains('is-paused')).toBe(true);
 await dispose(view);
});

test('a stale network status never animates a false active processing stage',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);
 const root=createRoot(container);
 await act(async()=>root.render(<FileProcessingVisual stage="processing" stale orderNo="FS-041" language="en"/>));
 const engine=container.querySelector('[data-testid="rteq-file-engine"]');
 expect(engine.classList.contains('is-paused')).toBe(true);
 expect(engine.classList.contains('is-stale')).toBe(true);
 expect(container.textContent).toContain('Live status temporarily unavailable');
 expect(container.textContent).toContain('OFFLINE');
 await act(async()=>root.unmount());container.remove();
});
