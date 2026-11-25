import React from 'react';
import {Link} from 'react-router-dom';
import {Clock3,MailCheck,ShieldCheck} from 'lucide-react';
import {useApp} from '../context';
import '../registration-review.css';

export default function RegistrationPending(){
 const{user,language}=useApp();
 const el=language==='el';
 const say=(en:string,gr:string)=>el?gr:en;
 const rejected=user?.registration_review_state==='rejected';
 return <main className="rteq-registration-pending" data-testid="registration-approval-pending">
  <div className="rteq-pending-symbol">{rejected?<ShieldCheck size={30}/>:<Clock3 size={30}/>}</div>
  <h1>{rejected?say('Registration review decision','Απόφαση ελέγχου εγγραφής'):
   say('Registration pending approval','Η εγγραφή αναμένει έγκριση')}</h1>
  <p>{rejected?say('Your registration was not approved. Please contact RTEQ if you believe this is an error.',
   'Η εγγραφή δεν εγκρίθηκε. Επικοινωνήστε με τη RTEQ αν θεωρείτε πως έγινε κάποιο λάθος.'):
   say('Your account has been received. Our team must review and approve it before you can access services or place orders.',
   'Λάβαμε την εγγραφή σας. Η ομάδα μας πρέπει να την ελέγξει και να την εγκρίνει πριν αποκτήσετε πρόσβαση στις υπηρεσίες ή κάνετε παραγγελίες.')}</p>
  {!user?.email_verified&&<div className="rteq-registration-email"><MailCheck size={18}/>
   {say('Please verify your email address. Approval cannot be completed before verification.',
    'Επιβεβαιώστε τη διεύθυνση email σας. Η έγκριση απαιτεί επαληθευμένο email.')}</div>}
  <p className="rteq-registration-hint">{say('You can sign in again to check your approval status.',
   'Μπορείτε να συνδεθείτε ξανά για να ελέγξετε την κατάσταση της αίτησής σας.')}</p>
  <Link to="/" className="btn secondary">{say('Back to website','Επιστροφή στην ιστοσελίδα')}</Link>
 </main>;
}
