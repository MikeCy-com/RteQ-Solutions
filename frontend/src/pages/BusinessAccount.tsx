import React,{useState} from 'react';
import {Link,Navigate} from 'react-router-dom';
import {Building2,ShieldCheck,ShoppingCart,FileText} from 'lucide-react';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PageHeading} from '../components/Elements';

export default function BusinessAccount(){
 const {user,language,error}=useApp();
 const [company,setCompany]=useState<any>(null);
 const approved=user?.account_type==='business'&&user?.business_approval_state==='approved';
 useResourceEffect(()=>{if(approved)api('/auth/business-account').then(setCompany).catch(error);},[approved,user?.id]);
 const label=(en:string,el:string)=>language==='el'?el:en;
 if(user?.account_type!=='business')return <Navigate to="/portal" replace/>;
 if(!approved)return <div data-testid="business-approval-pending"><PageHeading title={label('Business account review','Έλεγχος επαγγελματικού λογαριασμού')} subtitle="RTEQ OS"/><section className="detail-section"><Building2 size={29}/><h2>{user?.business_approval_state==='rejected'?label('Business verification requires attention','Η επαλήθευση της επιχείρησης χρειάζεται ενέργεια'):label('Your business account is awaiting approval','Ο επαγγελματικός λογαριασμός σας αναμένει έγκριση')}</h2><p>{label('Business management features are available only after RTEQ checks the VAT details, verifies the email and approves the company. You can still review your Shop orders and your personal profile.','Η διαχείριση επιχείρησης ενεργοποιείται μόνο όταν η RTEQ ελέγξει τον ΑΦΜ στο VIES, επαληθεύσει το email και εγκρίνει την εταιρεία. Μπορείτε να δείτε τις παραγγελίες και το προφίλ σας.')}</p><p><Link to="/portal/shop/orders">{label('My orders','Οι παραγγελίες μου')}</Link> · <Link to="/portal/profile">{label('My profile','Το προφίλ μου')}</Link></p></section></div>;
 return <div data-testid="business-account-dashboard"><PageHeading title={label('Business management','Διαχείριση επιχείρησης')} subtitle={company?.business_name||'RTEQ BUSINESS'}/><section className="detail-section"><ShieldCheck size={23}/><h2>{label('Approved business account','Εγκεκριμένος επαγγελματικός λογαριασμός')}</h2><p>{company?.business_name||'—'} · {company?.country_code||'—'} · {company?.vat_number||'—'}</p><p>{label('VAT verification','Επαλήθευση ΦΠΑ')}: {company?.vat_validation?.state||'—'}</p></section>
 <div className="shop-kpis"><Link to="/portal/vehicles">{label('My Garage','Το γκαράζ μου')}</Link><Link to="/portal/shop/orders"><ShoppingCart/>{label('Shop orders','Παραγγελίες καταστήματος')}</Link><Link to="/portal/invoices"><FileText/>{label('Invoices','Τιμολόγια')}</Link><Link to="/portal/files">{label('File Services','Υπηρεσίες αρχείων')}</Link><Link to="/portal/tools">{label('Tools and licences','Εργαλεία και άδειες')}</Link></div></div>;
}
