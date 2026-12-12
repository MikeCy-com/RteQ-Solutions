import React,{useEffect,useRef,useState} from 'react';
import {useApp} from '../context';
import {Button,Modal} from './Elements';

const actions={
 draft:['Save draft','Αποθήκευση προχείρου'],
 save:['Save changes','Αποθήκευση αλλαγών'],
 submit:['Submit for review','Υποβολή για έλεγχο'],
 publish:['Publish','Δημοσίευση'],
 withdraw:['Withdraw from website','Απόσυρση από τον ιστότοπο'],
 restore:['Restore draft','Επαναφορά προχείρου'],
};
type Action=keyof typeof actions;
type Choice={action:Action;subject:string;revision?:number};

// Apply only to explicitly connected editorial actions. The API still checks
// authorisation, revisions and the original review and publication requirements.
export function useEditConfirmation(){
 const {user,language}=useApp();
 const quick=user?.roles?.includes('super_admin')===true;
 const el=language==='el';
 const [pending,setPending]=useState<Choice|null>(null);
 const resolver=useRef<((answer:boolean)=>void)|null>(null);
 useEffect(()=>{
  setPending(null);
  return ()=>{resolver.current?.(false);resolver.current=null;};
 },[user?.id,quick]);
 const finish=(answer:boolean)=>{
  const resolve=resolver.current;
  resolver.current=null;setPending(null);resolve?.(answer);
 };
 const ask=(action:Action,subject:string,revision?:number)=>{
  if(!quick)return Promise.resolve(true);
  if(resolver.current)return Promise.resolve(false);
  return new Promise<boolean>(resolve=>{
   resolver.current=resolve;
   setPending({action,subject,revision});
  });
 };
 // Describe the action without inventing a business justification or logging form data.
 const note=(manual:string,action:string,scope:string,revision?:number)=>{
  if(!quick)return manual;
  return 'Super Admin confirmed '+action+' · '+scope+(revision!=null?' · v'+revision:'');
 };
 const label=pending?actions[pending.action][el?1:0]:'';
 const dialog=pending?<Modal open onClose={()=>finish(false)} title={label}
  description={pending.subject+(pending.revision!=null?' · v'+pending.revision:'')}>
  <div data-testid="edit-confirmation">
   <p>{pending.action==='publish'?(el?'Η αποθηκευμένη έκδοση θα εμφανιστεί στον ιστότοπο.':'The saved version will be visible on the website.'):
    pending.action==='draft'||pending.action==='submit'||pending.action==='restore'?(el?'Η δημοσίευση είναι ξεχωριστό βήμα.':'Publishing is a separate step.'):
    pending.action==='withdraw'?(el?'Το περιεχόμενο θα αφαιρεθεί από τον ιστότοπο.':'This content will be removed from the website.'):
    (el?'Να αποθηκευτούν οι αλλαγές;':'Save these changes?')}</p>
   <div className="form-actions">
    <Button type="button" variant="secondary" data-testid="edit-cancel" onClick={()=>finish(false)}>{el?'Άκυρο':'Cancel'}</Button>
    <Button type="button" data-testid="edit-confirm" onClick={()=>finish(true)}>{label}</Button>
   </div>
  </div>
 </Modal>:null;
 return {quick,ask,note,dialog};
}
