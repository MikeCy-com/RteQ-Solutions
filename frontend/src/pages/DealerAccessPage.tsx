import React from 'react';
import {useApp} from '../context';
import {Notice} from '../components/Elements';
import DealerAccessAdmin from '../components/DealerAccessAdmin';

export default function DealerAccessPage(){
 const{user,language}=useApp();
 if(!user?.permissions?.includes('dealer.relationships.manage'))return <Notice>{language==='el'?'Δεν επιτρέπεται η πρόσβαση.':'Access denied.'}</Notice>;
 return <DealerAccessAdmin/>;
}
