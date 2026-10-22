import React from 'react';

const labels:Record<string,[string,string]>={
 confirmed:['Verified','Επαληθευμένο'],needs_review:['Review required','Απαιτείται έλεγχος'],
 unsupported:['Not supported','Δεν υποστηρίζεται'],restricted:['Restricted','Περιορισμένο'],
};
const explanations:Record<string,[string,string]>={
 confirmed:['Catalogue compatibility is confirmed. Final pricing remains separately gated.','Η συμβατότητα έχει επιβεβαιωθεί στον κατάλογο. Η τελική τιμολόγηση παραμένει ξεχωριστά περιορισμένη.'],
 needs_review:['A reviewed fitment and lawful-service approval are required before submission.','Απαιτείται επαληθευμένη εφαρμογή και έγκριση νόμιμης υπηρεσίας πριν από την υποβολή.'],
 unsupported:['The catalogue marks this service as unsupported for the selected fitment.','Ο κατάλογος σημειώνει ότι η υπηρεσία δεν υποστηρίζεται για την επιλεγμένη εφαρμογή.'],
 restricted:['The catalogue marks this fitment as restricted. Submission is blocked.','Ο κατάλογος σημειώνει ότι αυτή η εφαρμογή είναι περιορισμένη. Η υποβολή είναι κλειστή.'],
};

export default function FileOrderFitment({items=[],language='en'}:{items:any[];language:string}){
 const rows=items.filter(item=>item.fitment);
 if(!rows.length)return null;
 const greek=language==='el';
 return <section className="file-order-fitment" data-testid="file-order-fitment">
  <h3>{greek?'Έλεγχος συμβατότητας':'Fitment review'}</h3>
  {rows.map(item=>{const state=item.fitment.state||'needs_review';return <article key={item.id} data-testid={`file-order-fitment-${item.id}`}>
   <strong>{typeof item.name==='string'?item.name:item.name?.[greek?'el':'en']||item.service_id}</strong>
   <span className={`fitment-state fitment-state-${state}`}>{labels[state]?.[greek?1:0]||state}</span>
   <p>{explanations[state]?.[greek?1:0]||explanations.needs_review[greek?1:0]}</p>
  </article>;})}
 </section>;
}
