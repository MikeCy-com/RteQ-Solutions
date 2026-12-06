import React,{useState} from 'react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {Button,Field,Notice} from './Elements';

export default function PosPrinterSettings({terminal,onChanged}:{terminal:any;onChanged:()=>Promise<void>}){
 const {language,error}=useApp(),el=language==='el',t=(en:string,gr:string)=>el?gr:en;
 const [name,setName]=useState(terminal.receipt_printer_name||''),[width,setWidth]=useState(terminal.receipt_width_mm||80),[auto,setAuto]=useState(!!terminal.auto_print_receipts),[printers,setPrinters]=useState<any[]>([]),[busy,setBusy]=useState(false);
 const discover=async()=>{setBusy(true);try{const desktop=(window as any).rteqPosDesktop;if(typeof desktop?.printers!=='function')throw new Error('Windows POS application required.');setPrinters(await desktop.printers());}catch(e){error(e);}finally{setBusy(false);}};
 const save=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);try{await api('/pos/terminals/'+encodeURIComponent(terminal.id)+'/receipt-printer','PUT',{revision:terminal.revision,receipt_printer_name:name,receipt_width_mm:Number(width),auto_print_receipts:auto});toast.success(t('Printer settings saved','Αποθηκεύτηκαν οι ρυθμίσεις εκτυπωτή'));await onChanged();}catch(e){error(e);}finally{setBusy(false);}};
 return <section className="pos-panel" data-testid="pos-printer-settings"><h2>{t('Receipt printer','Εκτυπωτής αποδείξεων')} · {terminal.name}</h2><Notice>{t('Select the installed Windows printer and configure the driver for the same roll width. A submitted print job does not prove that paper was printed.','Επιλέξτε εγκατεστημένο εκτυπωτή Windows και ίδιο πλάτος ρολού στον οδηγό. Η αποστολή δεν αποδεικνύει φυσική εκτύπωση.')}</Notice><Button variant="secondary" disabled={busy} onClick={discover}>{t('Discover printers','Αναζήτηση εκτυπωτών')}</Button>
 <form onSubmit={save}><Field label={t('Windows printer name','Όνομα εκτυπωτή Windows')}><input list="pos-existing-printer-list" maxLength={160} value={name} onChange={e=>setName(e.target.value)}/><datalist id="pos-existing-printer-list">{printers.map(p=><option key={p.name} value={p.name}>{p.displayName}</option>)}</datalist></Field><Field label={t('Paper width','Πλάτος χαρτιού')}><select value={width} onChange={e=>setWidth(Number(e.target.value))}><option value={58}>58 mm</option><option value={80}>80 mm</option></select></Field><Field label={t('Automatic print after settlement','Αυτόματη εκτύπωση μετά την εξόφληση')}><input type="checkbox" checked={auto} onChange={e=>setAuto(e.target.checked)}/></Field><Button disabled={busy||(auto&&!name.trim())}>{t('Save printer settings','Αποθήκευση ρυθμίσεων')}</Button></form></section>;
}
