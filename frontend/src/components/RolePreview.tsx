import React,{useState} from 'react';
import {buildWorkspaceNavigation} from '../workspace-navigation';
import {useApp} from '../context';
import './role-preview.css';

type Role={role:string;permissions:string[];name_en?:string;name_el?:string;scope_profile?:string};
export function compareCapabilities(before:string[],after:string[]){
 const a=new Set(before),b=new Set(after);
 return {
  added:[...b].filter(p=>!a.has(p)).sort(),
  removed:[...a].filter(p=>!b.has(p)).sort(),
  kept:[...a].filter(p=>b.has(p)).sort()
 };
}

export default function RolePreview({roles,current,draft}:{roles:Role[];current?:Role;draft?:string[]}){
 const {config,language,t}=useApp();
 const tr=(en:string,el:string)=>language==='el'?el:en;
 const [left,setLeft]=useState(''),[right,setRight]=useState('');
 const staff=roles.filter(r=>!['customer','dealer'].includes(r.role));
 const role=current||staff.find(r=>r.role===left)||staff[0];
 if(!role)return null;
 const compare=staff.find(r=>r.role===right&&r.role!==role.role);
 const grants=draft||compare?.permissions||role.permissions;
 const diff=compareCapabilities(role.permissions,grants);
 const {items,accountingChildren,marketingChildren}=buildWorkspaceNavigation(config?.admin_nav||[],grants);
 const entries=[...items,...accountingChildren,...marketingChildren];
 const name=(r:Role)=>(language==='el'?r.name_el:r.name_en)||r.role.replaceAll('_',' ');
 const heading=draft?tr('Preview changes before saving','Προεπισκόπηση αλλαγών πριν την αποθήκευση'):tr('Preview and compare staff roles','Προεπισκόπηση και σύγκριση ρόλων');
 return <details className="rteq-role-preview" data-testid="role-preview">
  <summary>{heading}</summary>
  {!draft&&<div className="rteq-role-selectors">
   <label>{tr('Current role','Τρέχων ρόλος')}
    <select value={role.role} onChange={event=>{setLeft(event.target.value);setRight('');}}>
     {staff.map(r=><option key={r.role} value={r.role}>{name(r)}</option>)}
    </select>
   </label>
   <label>{tr('Compare with','Σύγκριση με')}
    <select value={compare?.role||''} onChange={event=>setRight(event.target.value)}>
     <option value="">{tr('Select a second role','Επιλέξτε δεύτερο ρόλο')}</option>
     {staff.filter(r=>r.role!==role.role).map(r=><option key={r.role} value={r.role}>{name(r)}</option>)}
    </select>
   </label>
  </div>}
  <p>{tr('Data scope','Εύρος δεδομένων')} · {role.scope_profile||role.role}{compare?' → '+(compare.scope_profile||compare.role):''}</p>
  <h4>{tr('Workspace menu','Μενού διαχείρισης')} · {draft?tr('Unsaved selection','Μη αποθηκευμένη επιλογή'):name(compare||role)}</h4>
  <div className="rteq-role-items">{entries.map((item:any)=><span key={item.id}>{t(item.label_key)||item.id}</span>)}</div>
  {(!config?.admin_nav?.length||!entries.length)&&<p>{tr('No configured menu available.','Δεν υπάρχει διαθέσιμο μενού.')}</p>}
  {([['added',tr('Added','Προσθήκες')],['removed',tr('Removed','Αφαιρέσεις')],['kept',tr('Unchanged','Αμετάβλητα')]] as const).map(([field,label])=>
    (compare||draft||field==='kept')&&<details key={field} open={field!=='kept'&&diff[field].length>0}>
     <summary>{!compare&&!draft?tr('Permissions','Δικαιώματα'):label} · {diff[field].length}</summary>
     <div className="rteq-role-items">{diff[field].map(p=><code key={p}>{p}</code>)}</div>
    </details>)}
  <p>{tr('Preview for one role. Individual grants, denials, other roles and customer relationships can change actual access.',
    'Προεπισκόπηση ενός ρόλου. Ατομικά δικαιώματα, περιορισμοί, άλλοι ρόλοι και σχέσεις πελατών επηρεάζουν την πρόσβαση.')}</p>
 </details>;
}
