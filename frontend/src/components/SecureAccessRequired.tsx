import React from 'react';
import {ShieldCheck} from 'lucide-react';
import {useApp} from '../context';

export function SecureAccessRequired(){
 const{language}=useApp();
 return <div className="inline-form-error" role="alert" data-testid="secure-access-required"><ShieldCheck size={22}/><div>
  <strong>{language==='el'?'Απαιτείται ασφαλής σύνδεση HTTPS':'A secure HTTPS connection is required'}</strong>
  <p>{language==='el'?'Ανοίξτε την ασφαλή διεύθυνση ιστοσελίδας που παρέχει ο διαχειριστής σας για να συνδεθείτε ή να διαχειριστείτε τον λογαριασμό σας. Η διεύθυνση HTTP παρέχει μόνο πρόσβαση στις δημόσιες σελίδες.':'Open the secure website address provided by your administrator to sign in or manage your account. The HTTP address provides access to public pages only.'}</p>
 </div></div>;
}
