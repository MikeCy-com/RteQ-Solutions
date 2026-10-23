import React,{useMemo,useState} from 'react';
import {ArrowLeft,Building2,MapPin,PackageCheck,Search} from 'lucide-react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Empty,Field,Notice,PageHeading} from '../components/Elements';
import {money} from '../components/customer360/FinancePanel';

export default function PartnerPortal(){
 const{language,error}=useApp();
 const t=(en:string,el:string)=>language==='el'?el:en;
 const[profile,setProfile]=useState<any>(null),[missing,setMissing]=useState(false),[catalog,setCatalog]=useState<any[]>([]),[catalogLoading,setCatalogLoading]=useState(false),[catalogQuery,setCatalogQuery]=useState(''),[selectedVariants,setSelectedVariants]=useState<Record<string,string>>({}),[variantPrices,setVariantPrices]=useState<Record<string,any>>({}),[pricingProduct,setPricingProduct]=useState('');
 useResourceEffect(()=>{api('/sales/partners/portal').then(value=>{setProfile(value);setMissing(false);}).catch((err:any)=>{setMissing(true);if(err?.status!==404)error(err);});},[]);
 useResourceEffect(()=>{let active=true;if(profile?.status!=='active'){setCatalog([]);setCatalogLoading(false);return;}setCatalogLoading(true);api('/sales/partners/portal/catalog').then(value=>{if(active)setCatalog(value);}).catch((err:any)=>{if(active){setCatalog([]);error(err);}}).finally(()=>{if(active)setCatalogLoading(false);});return()=>{active=false;};},[profile?.id,profile?.status]);
 const visibleCatalog=useMemo(()=>{const query=catalogQuery.trim().toLocaleLowerCase();return query?catalog.filter(product=>`${product.title?.[language]||product.title?.en||''} ${product.sku||''} ${product.brand||''}`.toLocaleLowerCase().includes(query)):catalog;},[catalog,catalogQuery,language]);
 const chooseVariant=async(product:any,variantId:string)=>{setSelectedVariants(old=>({...old,[product.id]:variantId}));if(!variantId){setVariantPrices(old=>({...old,[product.id]:product.pricing}));return;}setVariantPrices(old=>({...old,[product.id]:null}));setPricingProduct(product.id);try{const params=new URLSearchParams({variant_id:variantId});const price=await api(`/sales/partners/portal/catalog/${encodeURIComponent(product.id)}/price?${params.toString()}`);setVariantPrices(old=>({...old,[product.id]:price}));}catch(err){error(err);}finally{setPricingProduct(old=>old===product.id?'':old);}};
 return <div className="sales-workspace" data-testid="partner-portal"><PageHeading title={t('Partner workspace','Χώρος συνεργάτη')} subtitle={t('Your organization’s RTEQ partner profile','Το προφίλ συνεργάτη του οργανισμού σας')} action={<Link className="btn secondary small" to="/portal"><ArrowLeft size={15}/>{t('Portal home','Αρχική πύλης')}</Link>}/>
  {!profile&&missing?<section className="detail-section"><Empty/><p>{t('RTEQ has not linked a partner profile to this organization yet. Contact your account manager.','Η RTEQ δεν έχει συνδέσει ακόμη προφίλ συνεργάτη με αυτόν τον οργανισμό. Επικοινωνήστε με τον υπεύθυνο λογαριασμού σας.')}</p></section>:profile&&<>
   <section className="detail-section"><div className="section-header"><h2><Building2 size={17}/>{profile.organization_name||profile.organization_id}</h2><Badge value={profile.status}/></div><div className="c360-metrics"><div><span>{t('Partner type','Τύπος συνεργάτη')}</span><strong>{profile.partner_type.replaceAll('_',' ')}</strong></div><div><span>{t('Commercial tier','Εμπορική βαθμίδα')}</span><strong>{profile.tier||'—'}</strong></div><div><span>{t('Target','Στόχος')}</span><strong>{profile.target_minor?money(profile.target_minor,profile.target_currency,language):'—'}</strong></div><div><span>{t('Contract','Σύμβαση')}</span><strong>{profile.contract_starts_at?.slice(0,10)||'—'} → {profile.contract_ends_at?.slice(0,10)||'—'}</strong></div></div></section>
   <section className="detail-section"><div className="section-header"><h2><MapPin size={17}/>{t('Territories','Περιοχές')}</h2></div>{profile.territory?.length?<p>{profile.territory.join(', ')}</p>:<p className="c360-muted">{t('No territory is recorded.','Δεν έχει καταχωριστεί περιοχή.')}</p>}</section>
   <section className="detail-section" data-testid="partner-approved-catalog"><div className="section-header"><h2><PackageCheck size={17}/>{t('Approved catalog and partner pricing','Εγκεκριμένος κατάλογος και τιμές συνεργάτη')}</h2></div>
    {profile.status!=='active'?<Notice>{t('Catalog access is available only while the partner profile and contract are active.','Η πρόσβαση στον κατάλογο είναι διαθέσιμη μόνο όταν το προφίλ και η σύμβαση του συνεργάτη είναι ενεργά.')}</Notice>:<>
     <Field label={t('Search approved products','Αναζήτηση εγκεκριμένων προϊόντων')}><div className="sales-header-actions"><Search size={16}/><input data-testid="partner-catalog-search" value={catalogQuery} onChange={e=>setCatalogQuery(e.target.value)} maxLength={100} placeholder={t('Product name, SKU or brand','Όνομα προϊόντος, SKU ή μάρκα')}/></div></Field>
     {catalogLoading?<p>{t('Loading approved catalog…','Φόρτωση εγκεκριμένου καταλόγου…')}</p>:visibleCatalog.length?<div className="c360-record-list">{visibleCatalog.map(product=>{const title=product.title?.[language]||product.title?.en||product.title?.el||product.sku;const description=product.description?.[language]||product.description?.en||product.description?.el||'';const selected=selectedVariants[product.id]||'';const price=variantPrices[product.id]||product.pricing;return <article className="c360-record" key={product.id} data-testid={`partner-product-${product.id}`}>
       <div className="c360-record-title">{product.image&&<img src={product.image} alt="" loading="lazy"/>}<div><strong>{title}</strong><small>{product.brand||product.sku||product.product_type}</small></div></div>
       {description&&<p>{description}</p>}
       {!!product.variants?.length&&<Field label={t('Variant','Παραλλαγή')}><select data-testid={`partner-product-variant-${product.id}`} value={selected} onChange={event=>chooseVariant(product,event.target.value)}><option value="">{t('Base product price','Βασική τιμή προϊόντος')}</option>{product.variants.map((variant:any)=><option key={variant.id} value={variant.id}>{variant.name||variant.sku||variant.id}</option>)}</select></Field>}
       <p className="c360-partner-price" data-testid={`partner-product-price-${product.id}`}>{pricingProduct===product.id?t('Calculating…','Υπολογισμός…'):price?.unit_price_minor>0?money(price.unit_price_minor,price.currency,language):t('Contact your account manager for pricing','Επικοινωνήστε με τον υπεύθυνο λογαριασμού για τιμή')}</p>
       <small>{t('Tax is not calculated. Ordering and payment are not enabled in this portal.','Δεν έχει υπολογιστεί φόρος. Η παραγγελία και η πληρωμή δεν είναι ενεργές σε αυτή την πύλη.')}</small>
      </article>;})}</div>:<Empty/>}
     </>}
   </section>
   {profile.payment_terms&&<section className="detail-section"><h2>{t('Payment terms on file','Καταχωρισμένοι όροι πληρωμής')}</h2><p>{profile.payment_terms}</p></section>}
   <p className="c360-muted">{t('Profile information is read-only. Catalog prices use the central pricing rules; tax is not calculated and this portal cannot accept orders or payments.','Τα στοιχεία προφίλ είναι μόνο για ανάγνωση. Οι τιμές καταλόγου χρησιμοποιούν τους κεντρικούς κανόνες τιμολόγησης· ο φόρος δεν υπολογίζεται και αυτή η πύλη δεν δέχεται παραγγελίες ή πληρωμές.')}</p>
  </>}
 </div>;
}
