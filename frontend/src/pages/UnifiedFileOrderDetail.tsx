import React from 'react';
import {useLocation} from 'react-router-dom';
import {useApp} from '../context';
import TuningOrderDetail from './TuningOrderDetail';
import {FileOrderWorkspace} from './WorkflowPages';

export default function UnifiedFileOrderDetail(){
 const{user}=useApp();const portal=useLocation().pathname.startsWith('/portal');
 const hasTechnicalWorkflow=user.permissions?.includes('tuning.orders.read')&&user.permissions?.includes('file.read');
 return !portal&&hasTechnicalWorkflow?<TuningOrderDetail/>:<FileOrderWorkspace/>;
}
