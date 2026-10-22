import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import QuoteCommercialTerms from './QuoteCommercialTerms';

const t=(english)=>english;

test('internal quote review shows saved commercial terms and internal notes',()=>{
 const markup=renderToStaticMarkup(React.createElement(QuoteCommercialTerms,{quote:{
  payment_terms:'50% deposit before dispatch',
  delivery_terms:'Delivery arranged after confirmation',
  warranty_terms:'Two year supplier warranty',
  license_terms:'Updates valid for twelve months',
  internal_notes:'Confirm stock with the supplier',
 },t}));

 expect(markup).toContain('Payment terms');
 expect(markup).toContain('50% deposit before dispatch');
 expect(markup).toContain('Delivery arranged after confirmation');
 expect(markup).toContain('Two year supplier warranty');
 expect(markup).toContain('Updates valid for twelve months');
 expect(markup).toContain('Internal notes');
 expect(markup).toContain('Confirm stock with the supplier');
});

test('quote terms section stays hidden when the draft contains no terms or internal notes',()=>{
 expect(renderToStaticMarkup(React.createElement(QuoteCommercialTerms,{quote:{},t}))).toBe('');
});
