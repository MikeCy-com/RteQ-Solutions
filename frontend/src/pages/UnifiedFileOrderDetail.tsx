import React from 'react';
import {useApp} from '../context';
import TuningOrderDetail from './TuningOrderDetail';
import {FileOrderWorkspace} from './WorkflowPages';

export default function UnifiedFileOrderDetail(){
 const{user}=useApp();
 const hasTechnicalWorkflow=user.permissions?.includes('tuning.orders.read')&&user.permissions?.includes('file.read');
 return hasTechnicalWorkflow?<TuningOrderDetail/>:<FileOrderWorkspace/>;
}
