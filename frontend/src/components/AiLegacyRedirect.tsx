import React from 'react';
import {Navigate,useLocation} from 'react-router-dom';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS,KNOWLEDGE_BASE} from '../ai-paths';
export default function AiLegacyRedirect(){const loc=useLocation();const suffix=loc.pathname.slice('/workspace/ai'.length);const target=suffix==='/knowledge'?KNOWLEDGE_BASE:suffix==='/settings'?AI_PROVIDER_SETTINGS:AI_ADMIN_ROOT+suffix;return <Navigate replace to={target+loc.search}/>;}