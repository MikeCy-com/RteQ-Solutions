import React from 'react';
import {Navigate,useLocation} from 'react-router-dom';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS,KNOWLEDGE_BASE} from '../ai-paths';
export default function AiLegacyRedirect(){
 const loc=useLocation(),suffix=loc.pathname.slice('/workspace/ai'.length);
 const target=suffix==='/knowledge'?KNOWLEDGE_BASE:['/settings','/providers'].includes(suffix)?AI_PROVIDER_SETTINGS:AI_ADMIN_ROOT+suffix;
 const destination=new URL(target,'https://rteq.invalid'),params=new URLSearchParams(loc.search);
 destination.searchParams.forEach((value,key)=>params.set(key,value));
 const query=params.toString();
 return <Navigate replace to={destination.pathname+(query?'?'+query:'')}/>;
}
