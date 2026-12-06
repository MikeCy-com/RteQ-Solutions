const test=require('node:test');
const assert=require('node:assert/strict');
const {resolveReceipt,receiptHtml}=require('../receipt-print.cjs');
const printers=[{name:'THERMAL',displayName:'Thermal printer'}];
function request(overrides={}){
 return {printerName:'THERMAL',paperWidthMm:58,language:'el',reprint:true,
 receipt:{id:'receipt-1',receipt_no:'POS-2026-000001',issued_at:'2026-12-05T10:00:00Z',
 terminal_name:'Counter',currency:'EUR',payment_method:'cash',issuer_snapshot:{
 legal_name:'RTEQ <script>alert(1)</script>',address:'Cyprus',vat_number:'TEST'},
 lines:[{name:'Tool & accessory',quantity:2,unit_price_minor:1000,subtotal_minor:1800,
 tax_minor:342,total_minor:2142,discount_minor:200,rate_basis_points:1900}],
 subtotal_minor:1800,tax_minor:342,amount_total_minor:2142,discount_minor:200,tendered_minor:3000,change_minor:858},...overrides};
}
test('thermal receipt validates printer, totals, paper width and settled receipt fields',()=>{
 const r=request();
 const valid=resolveReceipt(printers,r);
 assert.ok(valid);
 assert.equal(valid.paperWidthMm,58);
 assert.ok(resolveReceipt(printers,request({paperWidthMm:80})));
 for(const patch of [{printerName:'missing'},{paperWidthMm:70},{language:'xx'},{reprint:'false'},
 {receipt:{...r.receipt,tendered_minor:2000}},{receipt:{...r.receipt,tax_minor:100}},
 {receipt:{...r.receipt,lines:[]}},{receipt:{...r.receipt,currency:'USD'}},
 {receipt:{...r.receipt,lines:[{...r.receipt.lines[0],rate_basis_points:-1}]}}]){
 assert.equal(resolveReceipt(printers,request(patch)),null);
 }
});
test('reprints preserve fiscal number and mark copy, escape product and issuer text',()=>{
 const copy=receiptHtml(resolveReceipt(printers,request()));
 assert.ok(copy.includes('ΑΝΤΙΓΡΑΦΟ / ΕΠΑΝΕΚΤΥΠΩΣΗ'));
 assert.ok(copy.includes('POS-2026-000001'));
 assert.ok(copy.includes('&lt;script&gt;'));
 assert.ok(copy.includes('Tool &amp; accessory'));
 assert.ok(!copy.includes('<script>'));
 assert.ok(copy.includes('width:58mm'));
 const original=receiptHtml(resolveReceipt(printers,request({reprint:false,language:'en',paperWidthMm:80})));
 assert.ok(original.includes('width:80mm'));
 assert.ok(!original.includes('COPY / REPRINT'));
 assert.ok(original.includes('21.42 EUR'));
});
