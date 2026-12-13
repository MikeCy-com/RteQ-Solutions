import React from 'react';
import {Cpu,FileCheck2,Headphones,MessagesSquare,Monitor,ShieldCheck} from 'lucide-react';
import './ServiceIllustration.css';

const endpoints={
 files:[Cpu,FileCheck2],
 support:[MessagesSquare,Headphones],
 remote:[Monitor,ShieldCheck],
};

export default function ServiceIllustration({kind}:{kind:keyof typeof endpoints}){
 const [From,To]=endpoints[kind];
 // Shared coordinates keep the traces attached to both sockets at any width.
 return <svg className="service-circuit" data-testid={'circuit-'+kind} viewBox="0 0 360 128" aria-hidden="true" focusable="false">
  <g fill="none" stroke="currentColor">
   {[20,36,52,68,84,100].map(y=><path key={y} d={'M0 '+y+'h360'} opacity=".05"/>)}
   <path opacity=".3" d="M8 46H28L40 58M8 82H28L40 70M320 58L332 46H352M320 70L332 82H352"/>
   <path opacity=".5" strokeWidth="1.5" d="M112 48H135L155 28H205L225 48H248M112 80H135L155 100H205L225 80H248"/>
   <path strokeWidth="2" opacity=".65" d="M112 64H248"/>
   <path className="service-trace" pathLength="100" strokeLinecap="round" strokeWidth="4"
    d={kind==='support'?'M112 64H153L161 52L171 78L183 41L193 85L202 64H248':'M112 64H248'}/>
  </g>
  {[155,205].map(x=><g key={x} fill="currentColor"><circle cx={x} cy="28" r="3"/><circle cx={x} cy="100" r="3"/></g>)}
  <g fill="#fff" stroke="currentColor"><rect x="34" y="24" width="80" height="80" rx="20"/>
   <rect x="246" y="24" width="80" height="80" rx="20" stroke="#dd8709" fill="#fff6e2"/></g>
  <From x={54} y={44} size={40} strokeWidth={1.6} color="#213345"/>
  <To x={266} y={44} size={40} strokeWidth={1.6} color="#965400"/>
  <circle className="service-arrival" cx="315" cy="33" r="7" stroke="white" strokeWidth="3" fill="#ec920e"/>
 </svg>;
}
