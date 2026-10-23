import React,{useState} from 'react';
import {ArrowLeft,Building2,MapPin,PackageCheck} from 'lucide-react';
import {Link} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {Badge,Empty,PageHeading} from '../components/Elements';
import {money} from '../components/customer360/FinancePanel';

export default function PartnerPortal(){
 const{language,error}=useApp();
 const t=(en:string,el:string)=>language==='el'?el:en;
 const[profile,setProfile]=useState<any>(null),[missing,setMissing]=useState(false);
 useResourceEffect(()=>{api('/sales/partners/portal').then(value=>{setProfile(value);setMissing(false);}).catch((err:any)=>{setMissing(true);if(err?.status!==404)error(err);});},[]);
 return <div className="sales-workspace" data-testid="partner-portal"><PageHeading title={t('Partner workspace','Χώρος συνεργάτη')} subtitle={t('Your organization’s RTEQ partner profile','Το προφίλ συνεργάτη του οργανισμού σας')} action={<Link className="btn secondary small" to="/portal"><ArrowLeft size={15}/>{t('Portal home','Αρχική πύλης')}</Link>}/>
  {!profile&&missing?<section className="detail-section"><Empty/><p>{t('RTEQ has not linked a partner profile to this organization yet. Contact your account manager.','Η RTEQ δεν έχει συνδέσει ακόμη προφίλ συνεργάτη με αυτόν τον οργανισμό. Επικοινωνήστε με τον υπεύθυνο λογαριασμού σας.')}</p></section>:profile&&<>
   <section className="detail-section"><div className="section-header"><h2><Building2 size={17}/>{profile.organization_name||profile.organization_id}</h2><Badge value={profile.status}/></div><div className="c360-metrics"><div><span>{t('Partner type','Τύπος συνεργάτη')}</span><strong>{profile.partner_type.replaceAll('_',' ')}</strong></div><div><span>{t('Commercial tier','Εμπορική βαθμίδα')}</span><strong>{profile.tier||'—'}</strong></div><div><span>{t('Target','Στόχος')}</span><strong>{profile.target_minor?money(profile.target_minor,profile.target_currency,language):'—'}</strong></div><div><span>{t('Contract','Σύμβαση')}</span><strong>{profile.contract_starts_at?.slice(0,10)||'—'} → {profile.contract_ends_at?.slice(0,10)||'—'}</strong></div></div></section>
   <section className="detail-section"><div className="section-header"><h2><MapPin size={17}/>{t('Territories','Περιοχές')}</h2></div>{profile.territory?.length?<p>{profile.territory.join(', ')}</p>:<p className="c360-muted">{t('No territory is recorded.','Δεν έχει καταχωριστεί περιοχή.')}</p>}</section>
   <section className="detail-section"><div className="section-header"><h2><PackageCheck size={17}/>{t('Approved products','Εγκεκριμένα προϊόντα')}</h2></div>{profile.approved_product_ids?.length?<ul>{profile.approved_product_ids.map((id:string)=><li key={id}>{id}</li>)}</ul>:<Empty/>}</section>
   {profile.payment_terms&&<section className="detail-section"><h2>{t('Payment terms on file','Καταχωρισμένοι όροι πληρωμής')}</h2><p>{profile.payment_terms}</p></section>}
   <p className="c360-muted">{t('Profile information is read-only here. This page does not calculate partner prices, accept orders, or request payments.','Οι πληροφορίες προφίλ είναι μόνο για ανάγνωση. Αυτή η σελίδα δεν υπολογίζει τιμές συνεργάτη, δεν δέχεται παραγγελίες και δεν ζητά πληρωμές.')}</p>
  </>}
 </div>;
}

