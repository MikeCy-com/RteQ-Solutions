// Render only bounded receipt fields. No renderer-supplied HTML, URLs, scripts or options.
const {resolvePrinterTest}=require('./printer-policy.cjs');
const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const str=(v,max=200)=>typeof v==='string'&&v.trim().length>0&&v.length<=max&&!/[\x00-\x1f\x7f]/.test(v);
const minor=v=>Number.isSafeInteger(v)&&v>=0&&v<=10000000000;
function resolveReceipt(printers,request){
 const selection=resolvePrinterTest(printers,request);
 const r=request?.receipt;
 if(!selection||!r||!str(r.id,100)||!str(r.receipt_no,80)||!str(r.issued_at,80)||!Number.isFinite(Date.parse(r.issued_at))||
 !str(r.terminal_name)||r.currency!=='EUR'||!['cash','card'].includes(r.payment_method)||
 !r.issuer_snapshot||!['legal_name','address','vat_number'].every(k=>str(r.issuer_snapshot[k],500))||
 !Array.isArray(r.lines)||r.lines.length<1||r.lines.length>100||
 ![r.subtotal_minor,r.tax_minor,r.amount_total_minor,r.discount_minor??0].every(minor)||r.amount_total_minor<=0||
 r.subtotal_minor+r.tax_minor!==r.amount_total_minor||
 typeof request.reprint!=='boolean'||!['en','el'].includes(request.language))return null;
 for(const l of r.lines){
  if(!str(l.name,500)||!Number.isSafeInteger(l.quantity)||l.quantity<1||l.quantity>10000||
   ![l.unit_price_minor,l.subtotal_minor,l.tax_minor,l.total_minor,l.discount_minor??0].every(minor)||
   l.subtotal_minor+l.tax_minor!==l.total_minor||!Number.isSafeInteger(l.rate_basis_points)||l.rate_basis_points<0||l.rate_basis_points>10000)return null;
 }
 if(r.lines.reduce((a,l)=>a+l.total_minor,0)!==r.amount_total_minor||
 r.lines.reduce((a,l)=>a+l.subtotal_minor,0)!==r.subtotal_minor||
 r.lines.reduce((a,l)=>a+l.tax_minor,0)!==r.tax_minor||
 r.lines.reduce((a,l)=>a+(l.discount_minor??0),0)!==(r.discount_minor??0))return null;
 if(r.payment_method==='cash'&&(!minor(r.tendered_minor)||!minor(r.change_minor)||r.tendered_minor-r.change_minor!==r.amount_total_minor))return null;
 return {...selection,receipt:r,reprint:request.reprint,language:request.language};
}
function receiptHtml(selection){
 const {receipt:r,paperWidthMm:width,language,reprint}=selection,el=language==='el',t=(en,gr)=>el?gr:en;
 const money=n=>(n/100).toFixed(2)+' EUR';
 const row=(name,value)=>'<div class="row"><span>'+escape(name)+'</span><b>'+escape(value)+'</b></div>';
 const items=r.lines.map(l=>'<div class="item"><strong>'+escape(l.name)+'</strong>'+row(l.quantity+' × '+money(l.unit_price_minor),money(l.total_minor))+
 (l.discount_minor?row(t('Discount','Έκπτωση'),'-'+money(l.discount_minor)):'')+
 row(t('VAT','ΦΠΑ')+' '+(l.rate_basis_points/100).toFixed(2)+'%',money(l.tax_minor))+'</div>').join('');
 const date=new Intl.DateTimeFormat(el?'el-CY':'en-GB',{timeZone:'Europe/Nicosia',dateStyle:'medium',timeStyle:'short'}).format(new Date(r.issued_at));
 return '<!doctype html><html lang="'+language+'"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><style>'+
 '@page{margin:0}*{box-sizing:border-box}body{margin:0;padding:2mm;width:'+width+'mm;color:#000;font-family:Arial,sans-serif;font-size:10px;overflow-wrap:anywhere}h1{font-size:14px;text-align:center;margin:0 0 2mm}.center{text-align:center}.row{display:flex;justify-content:space-between;gap:2mm;margin:1mm 0}.row b{white-space:nowrap}.item{border-top:1px dashed #444;padding:2mm 0;break-inside:avoid}.total{font-size:13px;border-top:1px solid #000;padding-top:1mm}.copy{font-weight:bold;text-align:center;border:1px solid #000;padding:1mm}p{margin:1mm 0}</style></head><body>'+
 '<h1>'+escape(r.issuer_snapshot.legal_name)+'</h1><div class="center">'+escape(r.issuer_snapshot.address)+'<p>'+escape(t('VAT No.','Αρ. ΦΠΑ')+' '+r.issuer_snapshot.vat_number)+'</p></div>'+
 (reprint?'<p class="copy">'+t('COPY / REPRINT','ΑΝΤΙΓΡΑΦΟ / ΕΠΑΝΕΚΤΥΠΩΣΗ')+'</p>':'')+
 '<h1>'+t('RECEIPT','ΑΠΟΔΕΙΞΗ')+'</h1><p>'+escape(r.receipt_no)+'</p><p>'+escape(date)+' · '+escape(r.terminal_name)+'</p>'+items+
 row(t('Net','Καθαρή αξία'),money(r.subtotal_minor))+row(t('VAT','ΦΠΑ'),money(r.tax_minor))+
 '<div class="total">'+row(t('TOTAL','ΣΥΝΟΛΟ'),money(r.amount_total_minor))+'</div>'+
 row(t('Payment','Πληρωμή'),r.payment_method==='cash'?t('Cash','Μετρητά'):t('Card','Κάρτα'))+
 (r.payment_method==='cash'?row(t('Received','Εισπράχθηκαν'),money(r.tendered_minor))+row(t('Change','Ρέστα'),money(r.change_minor)):'')+
 '</body></html>';
}
module.exports={resolveReceipt,receiptHtml};
