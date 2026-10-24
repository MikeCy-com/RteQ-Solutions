import React,{useState} from 'react';
import {NavLink,Link,Outlet,useLocation,Navigate} from 'react-router-dom';
import {ArrowUpRight,Menu,X,LogOut,ShieldCheck,Globe2,UserRound} from 'lucide-react';
import {useApp} from '../context';
import {Icon} from './Elements';

export const LanguageSwitch=()=>{const{language,setLanguage}=useApp();return <div className="language-switch" data-testid="language-switch"><button data-testid="language-en" className={language==='en'?'selected':''} onClick={()=>setLanguage('en')}>EN</button><span>/</span><button data-testid="language-el" className={language==='el'?'selected':''} onClick={()=>setLanguage('el')}>ΕΛ</button></div>;};
const Branding=()=>{const{config}=useApp();return <Link data-testid="brand-home-link" className="brand" to="/"><img src={config.brand.logo} alt={config.brand.name} data-testid="brand-logo"/><span>AUTOMOTIVE SOLUTIONS</span></Link>;};
const Avatar=({user,small=false}:{user:any;small?:boolean})=><span className={`avatar ${small?'avatar-small':''}`}>{user.avatar_url?<img src={user.avatar_url} alt={user.name}/>:user.name.split(' ').map((x:string)=>x[0]).slice(0,small?1:2).join('')}</span>;

export const WorkspaceLayout=()=>{
 const{config,user,loading,t,signOut,error}=useApp();const[open,setOpen]=useState(false);const location=useLocation();const portal=location.pathname.startsWith('/portal');
 if(loading)return <div className="boot-screen"><span className="loader"/></div>;
 if(!user)return <Navigate to="/login" replace state={{from:location.pathname}}/>;
 const isStaff=user.roles.some((r:string)=>!['customer','dealer'].includes(r));
 if(!portal&&!isStaff)return <Navigate to="/portal" replace/>;
 const profilePath=portal?'/portal/profile':'/workspace/profile';
 const configuredNav=portal?config.portal_nav:config.admin_nav;
 const adminNav=!portal&&user.permissions.includes('dealer.relationships.manage')&&!configuredNav.some((n:any)=>n.id==='dealer_access')?
  [...configuredNav,{id:'dealer_access',label_key:'dealer_access',path:'/workspace/dealer-access',icon:'users',visible:true,permission:'dealer.relationships.manage'}]:configuredNav;
 const nav=adminNav.filter((n:any)=>n.visible&&(n.permissions?.some((permission:string)=>user.permissions.includes(permission))||(!n.permissions&&(!n.permission||user.permissions.includes(n.permission)))));
 const active=nav.find((n:any)=>location.pathname===n.path)||nav.filter((n:any)=>location.pathname.startsWith(n.path+'/')).sort((a:any,b:any)=>b.path.length-a.path.length)[0];
 const pageLabel=location.pathname===profilePath?'profile':active?.label_key||'workspace';
 return <div className="workspace-shell"><button data-testid="workspace-mobile-menu" className="mobile-menu-button" aria-label={t('menu')} onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>{open&&<button className="sidebar-scrim" data-testid="workspace-menu-overlay" aria-label={t('close')} onClick={()=>setOpen(false)}/>}
  <aside className={`workspace-sidebar ${open?'is-open':''}`}><Branding/>
   <Link to={profilePath} className="workspace-user workspace-user-link" data-testid="sidebar-profile" onClick={()=>setOpen(false)} aria-label={t('profile')}><Avatar user={user}/><div><strong data-testid="sidebar-user-name">{user.name}</strong><small data-testid="sidebar-user-role">{user.roles[0].replaceAll('_',' ')}</small></div><span className="online-dot"/></Link>
   <span className="nav-eyebrow">{portal?t('portal'):t('workspace')}</span><nav>{nav.map((n:any)=><NavLink key={n.id} end={n.path==='/workspace'||n.path==='/portal'} to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{t(n.label_key)}</span></NavLink>)}</nav>
   <div className="workspace-sidebar-bottom"><Link data-testid="workspace-my-profile" to={profilePath} onClick={()=>setOpen(false)}><UserRound size={17}/>{t('profile')}</Link>{isStaff&&<Link data-testid="workspace-switch" to={portal?'/workspace':'/portal'}><Icon name="layout"/>{portal?t('workspace'):t('portal')}<ArrowUpRight size={15}/></Link>}<Link data-testid="workspace-view-website" to="/"><Globe2 size={17}/>{t('preview')}<ArrowUpRight size={15}/></Link><button data-testid="workspace-logout" onClick={()=>signOut().catch(error)}><LogOut size={17}/>{t('logout')}</button><span className="workspace-version">RTEQ OS <span>WORKSPACE</span></span></div>
  </aside>
  <div className="workspace-main"><header className="workspace-header"><div className="breadcrumb" data-testid="workspace-breadcrumb"><span>RTEQ OS</span><span className="breadcrumb-slash">/</span><span>{t(pageLabel)}</span></div><div className="header-actions"><span className="secure-session" data-testid="secure-session"><ShieldCheck size={14}/>{t('security')}</span><LanguageSwitch/><Link to={profilePath} data-testid="header-profile" aria-label={t('profile')}><Avatar user={user} small/></Link></div></header><main className="workspace-content"><Outlet/></main><footer className="workspace-footer" data-testid="workspace-footer">RTEQ Solutions <span>© {new Date().getFullYear()}</span></footer></div>
 </div>;
};
