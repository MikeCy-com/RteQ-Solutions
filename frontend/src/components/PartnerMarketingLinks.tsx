import React,{useState} from 'react';
import {Copy,Download,Mail,MessageCircle} from 'lucide-react';
import {toast} from 'sonner';
import {download} from '../api';
import {buildPartnerShareUrl} from '../product-sharing';
import './PartnerMarketingLinks.css';

export default function PartnerMarketingLinks({product,language,referralCode}:{product:any;language:string;referralCode?:string}){
 const[copied,setCopied]=useState(false),[assetBusy,setAssetBusy]=useState(false);
 const t=(en:string,el:string)=>language==='el'?el:en;
 let path=product.path||(product.slug?`/products/${encodeURIComponent(product.slug)}`:'');
 if(language==='el'&&path&&!path.startsWith('/el/'))path=`/el${path}`;
 if(!path)return null;
 let url:string;
 try{url=buildPartnerShareUrl(path,referralCode||'',window.location.origin);}catch{return null;}
 const title=product.title?.[language]||product.title?.en||product.sku||t('RTEQ product','Προϊόν RTEQ');
 const shareText=encodeURIComponent(`${title} ${url}`);
 const downloadPack=async()=>{setAssetBusy(true);try{const safeName=String(product.slug||product.sku||product.id).toLowerCase().replace(/[^a-z0-9-]/g,'-').slice(0,60)||'product';await download(`/sales/partners/portal/catalog/${encodeURIComponent(product.id)}/asset-pack`,`rteq-partner-${safeName}.zip`);toast.success(t('Campaign pack downloaded.','Το πακέτο καμπάνιας λήφθηκε.'));}catch{toast.error(t('The campaign pack could not be downloaded.','Δεν ήταν δυνατή η λήψη του πακέτου καμπάνιας.'));}finally{setAssetBusy(false);}};
 const copy=async()=>{try{await navigator.clipboard.writeText(url);setCopied(true);window.setTimeout(()=>setCopied(false),1500);}catch{const input=document.querySelector<HTMLInputElement>(`[data-testid="partner-marketing-url-${product.id}"]`);input?.focus();input?.select();toast.error(t('Select and copy the product link.','Επιλέξτε και αντιγράψτε τον σύνδεσμο προϊόντος.'));}};
 return <div className="partner-marketing-links" data-testid={`partner-marketing-${product.id}`}>
  <label>{t('Share approved product page','Κοινοποίηση εγκεκριμένης σελίδας προϊόντος')}<input readOnly value={url} data-testid={`partner-marketing-url-${product.id}`} onFocus={event=>event.currentTarget.select()}/></label>
  <div className="partner-marketing-actions">
   <button type="button" onClick={copy} data-testid={`partner-marketing-copy-${product.id}`}><Copy size={14}/>{copied?t('Copied','Αντιγράφηκε'):t('Copy link','Αντιγραφή συνδέσμου')}</button>
   <a href={`https://wa.me/?text=${shareText}`} target="_blank" rel="noopener noreferrer" data-testid={`partner-marketing-whatsapp-${product.id}`}><MessageCircle size={14}/>WhatsApp</a>
   <a href={`https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(url)}`} target="_blank" rel="noopener noreferrer" data-testid={`partner-marketing-facebook-${product.id}`}>Facebook</a>
   <a href={`https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(url)}`} target="_blank" rel="noopener noreferrer" data-testid={`partner-marketing-linkedin-${product.id}`}>LinkedIn</a>
   <a href={`mailto:?subject=${encodeURIComponent(title)}&body=${shareText}`} data-testid={`partner-marketing-email-${product.id}`}><Mail size={14}/>Email</a>
   <button type="button" disabled={assetBusy} onClick={downloadPack} data-testid={`partner-marketing-download-${product.id}`}><Download size={14}/>{assetBusy?t('Preparing…','Προετοιμασία…'):t('Download campaign pack','Λήψη πακέτου καμπάνιας')}</button>
  </div>
  <small>{referralCode?t('Referral reporting starts only after a visitor opts in to session measurement.','Η αναφορά παραπομπών ξεκινά μόνο αφού ο επισκέπτης επιλέξει τη μέτρηση συνεδρίας.'):t('Share links are tagged for aggregate campaign reporting.','Οι σύνδεσμοι φέρουν ετικέτες για συγκεντρωτικές αναφορές καμπανιών.')}</small>
 </div>;
}
