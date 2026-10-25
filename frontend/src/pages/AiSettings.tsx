import React,{useState} from 'react';
import {KeyRound,ShieldCheck,Settings2,ArrowRight,Check,LockKeyhole} from 'lucide-react';
import {toast} from 'sonner';
import {api} from '../api';
import {useApp} from '../context';
import {useResourceEffect} from '../hooks';
import {AiNav} from '../components/AiShared';
import {PageHeading,Button,Field,Modal,Badge,Notice,DateText} from '../components/Elements';
import {InlineError} from '../components/InlineError';
import '../ai.css';

export default function AiSettings({embedded=false}:{embedded?:boolean}){
 const{t}=useApp();
 const[data,setData]=useState<any>(null),[selected,setSelected]=useState('openai');
 const[provider,setProvider]=useState<any>(null),[policy,setPolicy]=useState<any>(null);
 const[apiKey,setApiKey]=useState(''),[clear,setClear]=useState(false),[busy,setBusy]=useState(false);
 const[failure,setFailure]=useState<any>(null),[action,setAction]=useState<'provider'|'gateway'|null>(null);
 const[proof,setProof]=useState({current_password:'',current_code:''});
 const accept=(d:any)=>{
  setData(d);
  setPolicy({active_provider:d.active_provider,enabled:d.enabled,daily_limit:d.daily_limit,max_output_tokens:d.max_output_tokens,timeout_seconds:d.timeout_seconds,revision:d.revision});
  setProvider(d.providers.find((x:any)=>x.id===selected)||d.providers[0]);setApiKey('');setClear(false);
 };
 useResourceEffect(()=>{api('/ai/settings').then(accept).catch(setFailure);},[]);
 const choose=(id:string)=>{setSelected(id);setProvider(data.providers.find((p:any)=>p.id===id));setApiKey('');setClear(false);setFailure(null);};
 const begin=(a:'provider'|'gateway')=>{setProof({current_password:'',current_code:''});setAction(a);setFailure(null);};
 const close=()=>{if(!busy){setAction(null);setProof({current_password:'',current_code:''});}};
 const validateSaved=async()=>{
  setBusy(true);setFailure(null);
  try{accept(await api('/ai/settings/providers/'+provider.id+'/validate','POST'));toast.success(t('verified'));}
  catch(e){setFailure(e);}finally{setBusy(false);}
 };
 const confirm=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setFailure(null);
  try{
   const d=action==='provider'
    ?await api('/ai/settings/providers/'+provider.id,'PUT',{...proof,model:provider.model,base_url:provider.base_url,api_key:apiKey||null,clear_key:clear,revision:provider.revision,structured_output:provider.structured_output,usage_stream:provider.usage_stream})
    :await api('/ai/settings','PUT',{...proof,...policy});
   accept(d);setAction(null);setProof({current_password:'',current_code:''});toast.success(t('saved'));
  }catch(e){setFailure(e);}finally{setBusy(false);}
 };
 const original=data?.providers.find((p:any)=>p.id===selected);
 const dirty=provider&&(apiKey||clear||['model','base_url','structured_output','usage_stream'].some(k=>provider[k]!==original?.[k]));
 return <>
  {!embedded&&<><PageHeading title={t('ai_provider_settings')} subtitle={t('ai_no_universal_fallback')}/><AiNav/></>}
  <InlineError error={!action?failure:null} id="ai-settings-error"/>
  {data&&provider&&<div className="ai-settings-layout">
   <section className="ai-provider-section">
    <div className="ai-panel-heading"><KeyRound size={19}/><h2>{t('ai_provider')}</h2></div>
    <div className="ai-provider-picker">{data.providers.map((p:any)=><button key={p.id} disabled={busy} data-testid={`ai-provider-${p.id}`} className={selected===p.id?'selected':''} onClick={()=>choose(p.id)}><span>{p.name}</span><Badge value={p.validated?'verified':p.key_configured?'unverified':'inactive'}/></button>)}</div>
    <div className="ai-provider-form">
     <div className="ai-provider-status"><strong>{provider.name}</strong><span data-testid="ai-key-state"><LockKeyhole size={14}/>{t(provider.key_configured?'ai_key_stored':'ai_key_missing')}</span></div>
     <Field label={t('ai_model')}><input data-testid="ai-provider-model" value={provider.model} maxLength={160} onChange={e=>setProvider({...provider,model:e.target.value})}/></Field>
     <Field label={t('ai_base_url')}><input data-testid="ai-provider-url" value={provider.base_url} readOnly={provider.protocol!=='compatible'} onChange={e=>setProvider({...provider,base_url:e.target.value})} placeholder="https://"/></Field>
     <Field label={t(provider.key_configured?'ai_replace_key':'ai_api_key')}><input data-testid="ai-provider-key" type="password" autoComplete="new-password" value={apiKey} onChange={e=>setApiKey(e.target.value)} maxLength={1000} placeholder={provider.key_configured?'••••••••':''}/></Field>
     {provider.key_configured&&<label className="checkbox-label"><input data-testid="ai-provider-clear-key" type="checkbox" checked={clear} onChange={e=>setClear(e.target.checked)}/>{t('ai_clear_key')}</label>}
     <label className="checkbox-label"><input data-testid="ai-provider-schema" type="checkbox" checked={provider.structured_output} onChange={e=>setProvider({...provider,structured_output:e.target.checked})}/>{t('ai_structured_output')}</label>
     {provider.protocol==='compatible'&&<label className="checkbox-label"><input data-testid="ai-provider-stream-usage" type="checkbox" checked={provider.usage_stream} onChange={e=>setProvider({...provider,usage_stream:e.target.checked})}/>{t('ai_stream_usage')}</label>}
     <div className="ai-settings-actions">
      <Button data-testid="ai-save-provider" disabled={busy||!provider.model||!provider.base_url} onClick={()=>begin('provider')}>{t('ai_save_provider')}<ArrowRight size={15}/></Button>
      <Button variant="secondary" data-testid="ai-validate-provider" disabled={busy||!provider.key_configured||!!dirty} onClick={validateSaved}><ShieldCheck size={15}/>{t('ai_test_provider')}</Button>
     </div>
     {provider.validated_at&&<small data-testid="ai-provider-validated-at">{t('verified')}: <DateText value={provider.validated_at}/></small>}
    </div>
   </section>
   <section className="ai-gateway-policy">
    <div className="ai-panel-heading"><Settings2 size={18}/><h2>{t('ai_gateway')}</h2><Badge value={data.enabled?'active':'inactive'}/></div>
    <div className="ai-policy-body">
     <Field label={t('ai_active_provider')}><select data-testid="ai-active-provider" value={policy.active_provider} onChange={e=>setPolicy({...policy,active_provider:e.target.value,enabled:false})}>{data.providers.map((p:any)=><option key={p.id} value={p.id} label={p.name}/>)}</select></Field>
     <label className="checkbox-label ai-enable-switch"><input data-testid="ai-enable-generation" type="checkbox" checked={policy.enabled} disabled={!data.providers.find((p:any)=>p.id===policy.active_provider)?.validated} onChange={e=>setPolicy({...policy,enabled:e.target.checked})}/>{t('ai_enable')}</label>
     <p>{t('ai_enable_note')}</p>
     {[['daily_limit','ai_daily_limit',1,500],['max_output_tokens','ai_max_tokens',300,4000],['timeout_seconds','ai_timeout',15,120]].map(([key,label,min,max])=><Field key={String(key)} label={t(String(label))}><input data-testid={`ai-policy-${key}`} type="number" min={Number(min)} max={Number(max)} value={policy[String(key)]} onChange={e=>setPolicy({...policy,[String(key)]:Number(e.target.value)})}/></Field>)}
     <Button data-testid="ai-save-gateway" disabled={busy} onClick={()=>begin('gateway')}>{t('save')}<Check size={15}/></Button>
    </div>
    <Notice>{t('ai_compatibility_note')}</Notice>
   </section>
  </div>}
  <Modal open={!!action} onClose={close} title={t('security')} description={t('step_up_explanation')}>
   <InlineError error={failure} id="ai-settings-proof-error"/>
   <form onSubmit={confirm}>
    <Field label={t('current_password')}><input data-testid="ai-settings-current-password" type="password" autoComplete="current-password" required value={proof.current_password} onChange={e=>setProof({...proof,current_password:e.target.value})}/></Field>
    <Field label={t('security_code_or_recovery')}><input data-testid="ai-settings-current-code" required autoComplete="one-time-code" maxLength={64} value={proof.current_code} onChange={e=>setProof({...proof,current_code:e.target.value.slice(0,64)})}/></Field>
    <div className="form-actions"><Button variant="secondary" type="button" data-testid="ai-settings-proof-cancel" disabled={busy} onClick={close}>{t('cancel')}</Button><Button data-testid="ai-settings-proof-confirm" disabled={busy}>{t('save')}<Check size={15}/></Button></div>
   </form>
  </Modal>
 </>;
}
