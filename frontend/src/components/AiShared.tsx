import React from 'react';
import {Link,useLocation} from 'react-router-dom';
import {BrainCircuit,BookOpen,ShieldCheck,Network,Settings2,ArrowLeft} from 'lucide-react';
import {useApp} from '../context';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS,KNOWLEDGE_BASE} from '../ai-paths';
export const AiNav=()=>{
 const{user,t}=useApp();const loc=useLocation();const portal=loc.pathname.startsWith('/portal');const root=portal?'/portal/assistant':AI_ADMIN_ROOT;
 const links=[{key:'ai_assistant',label:'ai_assistant',path:root,icon:BrainCircuit},{key:'ai_readiness',label:'ai_readiness',path:root+'/readiness',icon:ShieldCheck},
  {key:'ai_knowledge',label:'knowledge',path:portal?'/portal/knowledge':KNOWLEDGE_BASE,icon:BookOpen}];
 if(!portal)links.push({key:'ai_connectors',label:'ai_connectors',path:AI_ADMIN_ROOT+'/connectors',icon:Network});
 if(user.permissions.includes('ai.manage'))links.push({key:'ai_gateway',label:'ai_gateway',path:AI_PROVIDER_SETTINGS,icon:Settings2});
 return <>{!portal&&<Link className="back-link" data-testid="ai-back-integrations" to="/workspace/settings?tab=integrations"><ArrowLeft size={14}/>{t('ai_integration_location')}</Link>}<nav className="ai-subnav" aria-label="RTEQ AI">{links.map(x=><Link key={x.key} to={x.path} data-testid={`ai-nav-${x.key}`} className={loc.pathname===x.path?'active':''}><x.icon size={16}/>{t(x.label)}</Link>)}</nav></>;
};
export const ScoreBar=({label,value,verified=false}:{label:string;value:number;verified?:boolean})=><div className={`ai-score-bar ${verified?'verified':''}`}><div><span>{label}</span><strong>{value}%</strong></div><div className="ai-bar-track"><span style={{width:Math.max(0,Math.min(100,value))+'%'}}/></div></div>;
export const AiEmpty=({title,detail,action}:{title:string;detail?:string;action?:React.ReactNode})=><div className="ai-empty"><BrainCircuit size={38} strokeWidth={1.1}/><h2 data-testid="ai-empty-title">{title}</h2>{detail&&<p>{detail}</p>}{action}</div>;