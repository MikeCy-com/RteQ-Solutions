import React from 'react';

export default function QuoteCommercialTerms({quote,t}:{quote:any;t:(en:string,el:string)=>string}){
 const terms=[
  [t('Payment terms','Όροι πληρωμής'),quote.payment_terms],
  [t('Delivery terms','Όροι παράδοσης'),quote.delivery_terms],
  [t('Warranty terms','Όροι εγγύησης'),quote.warranty_terms],
  [t('License terms','Όροι άδειας'),quote.license_terms],
 ].filter(([,value])=>typeof value==='string'&&value.trim());
 if(!terms.length&&!quote.internal_notes)return null;
 return <section className="sales-quote-terms-view" data-testid="sales-quote-terms-view"><h3>{t('Commercial terms and internal notes','Εμπορικοί όροι και εσωτερικές σημειώσεις')}</h3>{terms.length>0&&<dl>{terms.map(([label,value]:any)=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}{quote.internal_notes&&<div className="sales-quote-internal-notes"><strong>{t('Internal notes','Εσωτερικές σημειώσεις')}</strong><p>{quote.internal_notes}</p></div>}</section>;
}
