import React from 'react';
import {useApp} from '../context';
import {PublicSEO} from './PublicV2';
import WebsiteChat from '../components/WebsiteChat';
import '../public-ai.css';

export default function PublicAiAssistant(){
 const{user,language}=useApp();
 return <div className="v2-content-page public-ai-page"><PublicSEO/>
  <h1>{language==='el'?'Βοηθός RTEQ':'RTEQ Online Assistant'}</h1>
  <WebsiteChat inline key={user?.id||'guest'}/>
 </div>;
}
