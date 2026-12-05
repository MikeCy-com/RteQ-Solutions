import {api} from '../api';

const attempted=new Set<string>();
export function desktopPrintingAvailable(){
 return typeof (window as any).rteqPosDesktop?.printReceipt==='function';
}
export async function printArchivedReceipt(receiptId:string,terminal:any,language:string,reprint:boolean){
 if(!desktopPrintingAvailable())throw new Error('Use the updated Windows POS application to print receipts.');
 if(!terminal?.receipt_printer_name||![58,80].includes(terminal.receipt_width_mm))throw new Error('Configure a receipt printer on this terminal.');
 // Always retrieve the immutable, scoped archive, never print the editable cart.
 const receipt=await api('/pos/receipts/'+encodeURIComponent(receiptId));
 const result=await (window as any).rteqPosDesktop.printReceipt({receipt,printerName:terminal.receipt_printer_name,
  paperWidthMm:terminal.receipt_width_mm,language:language==='el'?'el':'en',reprint});
 if(!result?.success)throw new Error(result?.reason||'Print job failed.');
}
export async function automaticReceiptPrint(receiptId:string,terminal:any,language:string){
 if(!terminal?.auto_print_receipts||!desktopPrintingAvailable()||attempted.has(receiptId))return false;
 attempted.add(receiptId);
 await printArchivedReceipt(receiptId,terminal,language,false);
 return true;
}
