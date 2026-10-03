import React,{useState} from 'react';
import {Link,useNavigate,useSearchParams} from 'react-router-dom';
import {ArrowRight,ArrowLeft,ShieldCheck,Eye,EyeOff,LockKeyhole} from 'lucide-react';
import {QRCodeSVG} from 'qrcode.react';
import {useApp} from '../context';
import {api} from '../api';
import {Field,Button} from '../components/Elements';
import {LanguageSwitch} from '../components/Layouts';
export default function AuthPage({mode='login'}:{mode?:'login'|'register'|'setup'}){
 const{config,t,language,signIn,error}=useApp();const navigate=useNavigate();const[params]=useSearchParams();
 const[form,setForm]=useState({name:'',business_name:'',email:'',password:''}),[challenge,setChallenge]=useState<any>(null),[code,setCode]=useState(''),[busy,setBusy]=useState(false),[show,setShow]=useState(false);
 const submit=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);try{let d;
 if(challenge)d=await api('/auth/mfa','POST',{challenge:challenge.challenge,code});
 else if(mode==='setup')d=await api('/auth/setup','POST',{token:params.get('key')||'',name:form.name,password:form.password});
 else if(mode==='register')d=await api('/auth/register','POST',{...form,language});
 else d=await api('/auth/login','POST',{email:form.email,password:form.password});
 if(d.mfa_required){setChallenge(d);setCode('');}else{signIn(d);navigate(d.user.roles.some((r:string)=>!['customer','dealer'].includes(r))?'/workspace':'/portal');}
 }catch(e){error(e);}finally{setBusy(false);}};
 return <div className="auth-page"><div className="auth-visual" style={{backgroundImage:`url(${config.brand.hero_image})`}}><Link data-testid="auth-logo-link" to="/"><img src={config.brand.logo} alt={config.brand.name}/></Link><div><span className="eyebrow">RTEQ SOLUTIONS</span><h2 data-testid="auth-brand-title">{config.content[language].hero_title}<br/><span>{config.content[language].hero_highlight}</span></h2><p data-testid="auth-brand-description">{config.content[language].hero_subtitle}</p></div><span className="auth-visual-footer" data-testid="auth-location">{config.content[language].location}</span></div><div className="auth-panel"><div className="auth-top"><Link data-testid="auth-back-site" to="/"><ArrowLeft size={17}/>{t('back_to_site')}</Link><LanguageSwitch/></div><div className="auth-form-wrap"><div className="auth-symbol">{challenge?<ShieldCheck size={25}/>:<LockKeyhole size={25}/>}</div><span className="eyebrow" data-testid="auth-eyebrow">RTEQ OS</span><h1 data-testid="auth-title">{challenge?t('mfa_title'):t(mode==='setup'?'owner_setup':mode==='register'?'welcome':'welcome_back')}</h1><p data-testid="auth-description">{challenge?t('mfa_instructions'):t(mode==='setup'?'setup_hint':mode==='register'?'register_subtitle':'login_subtitle')}</p>
 <form onSubmit={submit} data-testid="auth-form">{challenge?<>{challenge.enrollment&&<div className="mfa-enrollment" data-testid="mfa-enrollment"><QRCodeSVG value={challenge.provisioning_uri} size={170}/><code data-testid="mfa-setup-secret">{challenge.secret}</code></div>}<Field label={t('mfa_code')}><input data-testid="mfa-code" value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,'').slice(0,6))} pattern="[0-9]{6}" inputMode="numeric" autoComplete="one-time-code" required autoFocus/></Field></>:<>
 {mode!=='login'&&<Field label={t('name')}><input data-testid="auth-name" autoComplete="name" value={form.name} required minLength={2} onChange={e=>setForm({...form,name:e.target.value})}/></Field>}
 {mode==='register'&&<Field label={t('business_name')}><input data-testid="auth-business" autoComplete="organization" value={form.business_name} required minLength={2} onChange={e=>setForm({...form,business_name:e.target.value})}/></Field>}
 {mode!=='setup'&&<Field label={t('email')}><input data-testid="auth-email" type="email" autoComplete="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})} required/></Field>}
 <Field label={t('password')} hint={mode!=='login'?t('password_hint'):undefined}><div className="password-input"><input data-testid="auth-password" type={show?'text':'password'} autoComplete={mode==='login'?'current-password':'new-password'} value={form.password} onChange={e=>setForm({...form,password:e.target.value})} required minLength={mode==='login'?1:12}/><button type="button" data-testid="password-toggle" onClick={()=>setShow(!show)} aria-label={t('password')}>{show?<EyeOff size={18}/>:<Eye size={18}/>}</button></div></Field></>}
 <Button data-testid="auth-submit" disabled={busy}>{busy?t('loading'):t(challenge?'mfa_verify':mode==='login'?'login':mode==='setup'?'continue':'register')}<ArrowRight size={17}/></Button></form>
 {mode!=='setup'&&!challenge&&<div className="auth-switch">{t(mode==='login'?'no_account':'have_account')} <Link key={mode} to={mode==='login'?'/register':'/login'} data-testid="auth-switch-link">{t(mode==='login'?'register':'login')}</Link></div>}<div className="auth-security"><ShieldCheck size={14}/>RTEQ SOLUTIONS · SECURE ACCESS</div></div></div></div>;
}