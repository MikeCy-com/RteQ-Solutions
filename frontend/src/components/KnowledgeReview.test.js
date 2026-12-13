import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {KnowledgeReview,needsAnotherReviewer} from './KnowledgeReview';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('review compares the primary text, translated copy and public metadata',()=>{
 const node=document.createElement('div'),root=createRoot(node);
 const old={language:'en',title:'Old headline',content:'Old approved answer',slug:'old-address',translations:{el:{title:'Πριν',content:'Παλαιό κείμενο'}}};
 const article={...old,ai_ready:true,website_visible:true,approved_snapshot:old,revision:7,has_draft_changes:true,
  title:'New headline',content:'Draft answer',slug:'new-address',action:'approve',translations:{el:{title:'Μετά',content:'Νέο κείμενο'}},
  resolution_origin:{review:true},created_by:'writer',resolution_editor:'editor'};
 expect(needsAnotherReviewer(article,'writer')).toBe(true);
 expect(needsAnotherReviewer(article,'editor')).toBe(true);
 expect(needsAnotherReviewer(article,'other')).toBe(false);
 act(()=>root.render(<KnowledgeReview article={article} language="en" userId="writer"/>));
 expect(node.querySelector('[role="alert"]').textContent).toContain('Another reviewer');
 expect(node.querySelectorAll('.review-field.changed').length).toBe(5);
 expect(node.textContent).toContain('Old approved answer');
 expect(node.textContent).toContain('Draft answer');
 expect(node.textContent).toContain('Παλαιό κείμενο');
 expect(node.textContent).toContain('Νέο κείμενο');
 act(()=>root.render(<KnowledgeReview article={{...article,action:'withdraw'}} language="en" userId="other"/>));
 expect(node.textContent).toContain('Old approved answer');
 expect(node.textContent).not.toContain('Draft answer');
 act(()=>root.unmount());
});
