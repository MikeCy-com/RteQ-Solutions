import AdminSearch from './AdminSearch';
import React,{useState} from 'react';
import {NavLink,Link,useLocation,Navigate} from 'react-router-dom';
import {WorkspaceOutlet as Outlet} from './WorkspacePageBoundary';
import {ArrowUpRight,Menu,X,LogOut,ShieldCheck,Globe2} from 'lucide-react';
import {useApp} from '../context';
import {appMode,portalHome,staffAccount} from '../app-mode';
import {Icon} from './Elements';
import InstallRteQ from './InstallRteQ';
import StaffEventBell from './StaffEventBell';
import PortalNotificationBell from './PortalNotificationBell';
import './RteqWorkspacePolish.css';
import {buildWorkspaceNavigation} from '../workspace-navigation';
import '../workspace-navigation.css';

export const LanguageSwitch=()=>{const{language,setLanguage}=useApp();return <div className="language-switch" data-testid="language-switch"><button data-testid="language-en" className={language==='en'?'selected':''} onClick={()=>setLanguage('en')}>EN</button><span>/</span><button data-testid="language-el" className={language==='el'?'selected':''} onClick={()=>setLanguage('el')}>ΕΛ</button></div>;};
const Branding=({to,onClick}:{to:string;onClick:()=>void})=>{const{config,language}=useApp();return <Link data-testid="brand-home-link" className="brand" to={to} onClick={onClick} aria-label={language==='el'?'Αρχική λογαριασμού':'Account home'}><img src={config.brand.logo && config.brand.logo!=="/brand/logo.png"?config.brand.logo:"/brand/rteq-logo.svg"} alt={config.brand.name} data-testid="brand-logo"/><span>AUTOMOTIVE SOLUTIONS</span></Link>;};
const Avatar=({user,small=false}:{user:any;small?:boolean})=><span className={`avatar ${small?'avatar-small':''}`}>{user.avatar_url?<img src={user.avatar_url} alt={user.name}/>:user.name.split(' ').map((x:string)=>x[0]).slice(0,small?1:2).join('')}</span>;

export const WorkspaceLayout=()=>{
 const{config,user,loading,t,signOut,error,language}=useApp();const[open,setOpen]=useState(false);const location=useLocation();const portal=location.pathname.startsWith('/portal');
 if(loading)return <div className="boot-screen"><span className="loader"/></div>;
 if(!user)return <Navigate to="/login" replace state={{from:location.pathname}}/>;
 const isStaff=staffAccount(user);
 if(!portal&&!isStaff)return <Navigate to={portalHome(user)} replace/>;
 // Personal accounts are shopping-only. Business management requires recorded approval.
 if(portal&&user.account_type==='individual'&&!['/portal/assistant','/portal/shop/orders','/portal/shop/favorites','/portal/invoices','/portal/profile'].some(path=>location.pathname===path))
  return <Navigate to="/portal/shop/orders" replace/>;
 if(portal&&user.account_type==='business'&&user.business_approval_state!=='approved'&&!['/portal/assistant','/portal/business/pending','/portal/shop/orders','/portal/shop/favorites','/portal/profile'].some(path=>location.pathname===path))
  return <Navigate to="/portal/business/pending" replace/>;
 const profilePath=portal?'/portal/profile':'/workspace/profile';
 const configuredNav=portal?config.portal_nav:config.admin_nav;
 const navigation=buildWorkspaceNavigation(configuredNav,user.permissions,portal);
 const shopPersonal=user.roles.some((role:string)=>['customer','dealer'].includes(role));
 const nav=portal?[...navigation.items.filter((item:any)=>item.id!=='knowledge'&&!['/portal/profile','/portal/knowledge','/portal/assistant','/portal/messages'].includes(item.path)&&(user.account_type!=='individual'||['shop_orders'].includes(item.id))),...(shopPersonal?[{id:'customer_assistant',label_key:'messages',path:'/portal/assistant',icon:'message',visible:true},{id:'shop_favorites',label_key:'favorites',path:'/portal/shop/favorites',icon:'heart',visible:true}]:[]),...(user.account_type==='business'&&user.business_approval_state==='approved'?[{id:'business_dashboard',label_key:'business',path:'/portal/business',icon:'building',visible:true}]:[])]:navigation.items;
 const allNav=[...nav,...navigation.accountingChildren,...navigation.marketingChildren];
 const active=allNav.find((n:any)=>location.pathname===n.path)||allNav.filter((n:any)=>location.pathname.startsWith(n.path+'/')).sort((a:any,b:any)=>b.path.length-a.path.length)[0];
 const pageLabel=location.pathname===profilePath?'profile':active?.label_key||(location.pathname.startsWith('/workspace/pos')?'pos':'workspace');
 const navigationLabel=(item:any)=>portal&&item.path==='/portal/vehicles'?(language==='el'?'Το γκαράζ μου':'My Garage'):item.id==='customer_assistant'?(language==='el'?'Βοηθός AI RTEQ':'RTEQ AI Assistant'):item.id==='shop_favorites'?(language==='el'?'Αγαπημένα':'Favourites'):item.id==='business_dashboard'?(language==='el'?'Επιχείρηση':'Business'):!portal&&item.id==='settings'?(language==='el'?'Διαχείριση':'Administration'):!portal&&item.id==='sales'?(language==='el'?'Άμεσες πωλήσεις':'Direct Sales'):!portal&&item.id==='crm_leads'?(language==='el'?'CRM · Επαφές & Υποψήφιοι':'CRM · Leads & Contacts'):t(item.label_key);
 const crumbLabel=location.pathname===profilePath?t('profile'):active?navigationLabel(active):t(pageLabel);
 return <div className="workspace-shell"><button data-testid="workspace-mobile-menu" className="mobile-menu-button" aria-expanded={open} aria-controls="rteq-account-menu" aria-label={t(open?'close':'menu')} onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>{open&&<button className="sidebar-scrim" data-testid="workspace-menu-overlay" aria-label={t('close')} onClick={()=>setOpen(false)}/>}
  <aside id="rteq-account-menu" className={`workspace-sidebar ${open?'is-open':''}`}><Branding to={portal?portalHome(user):'/workspace'} onClick={()=>setOpen(false)}/>
   <Link to={profilePath} className="workspace-user workspace-user-link" data-testid="sidebar-profile" onClick={()=>setOpen(false)} aria-label={t('profile')}><Avatar user={user}/><div><strong data-testid="sidebar-user-name">{user.name}</strong><small data-testid="sidebar-user-role">{user.roles[0].replaceAll('_',' ')}</small></div><span className="online-dot"/></Link>
   <span className="nav-eyebrow">{portal?t('portal'):t('workspace')}</span><nav>{nav.map((n:any)=>n.id==='accounting'?<div className="workspace-nav-group" key={n.id} data-testid="workspace-nav-group-accounting">{n.canNavigate===false?<span className="workspace-nav-parent disabled" data-testid="workspace-nav-accounting"><Icon name={n.icon}/><span>{navigationLabel(n)}</span></span>:<NavLink className="workspace-nav-parent" end={n.path==='/workspace'} to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>}{navigation.accountingChildren.length>0&&<div className="workspace-nav-children">{navigation.accountingChildren.map((child:any)=><NavLink key={child.id} end to={child.path} data-testid={`workspace-nav-${child.id}`} onClick={()=>setOpen(false)}><span>{child.id==='sales'?(language==='el'?'Άμεσες πωλήσεις':'Direct Sales'):t(child.label_key)}</span></NavLink>)}</div>}</div>:n.id==='marketing'?<div className="workspace-nav-group" key={n.id} data-testid="workspace-nav-group-marketing">{n.canNavigate===false?<span className="workspace-nav-parent disabled" data-testid="workspace-nav-marketing"><Icon name={n.icon}/><span>{navigationLabel(n)}</span></span>:<NavLink className="workspace-nav-parent" end to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>}{navigation.marketingChildren.length>0&&<div className="workspace-nav-children">{navigation.marketingChildren.map((child:any)=><NavLink key={child.id} end to={child.path} data-testid={`workspace-nav-${child.id}`} onClick={()=>setOpen(false)}><span>{child.id==='social_commerce'?(language==='el'?'Κοινωνικό εμπόριο':'Social Commerce'):t(child.label_key)}</span></NavLink>)}</div>}</div>:<NavLink key={n.id} end={n.path==='/workspace'||n.path==='/portal'} to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>)}</nav>
   <div className="workspace-sidebar-bottom">{!appMode&&<InstallRteQ el={language==='el'}/>}{isStaff&&<Link data-testid="workspace-switch" to={portal?'/workspace':'/portal'}><Icon name="layout"/>{portal?t('workspace'):t('portal')}<ArrowUpRight size={15}/></Link>}{!appMode&&<Link data-testid="workspace-view-website" to="/" target="_blank" rel="noopener noreferrer"><Globe2 size={17}/>{t('preview')}<ArrowUpRight size={15}/></Link>}<button data-testid="workspace-logout" onClick={()=>signOut().catch(error)}><LogOut size={17}/>{t('logout')}</button><span className="workspace-version">RTEQ OS <span>{portal?'PORTAL':'WORKSPACE'}</span></span></div>
  </aside>
  <div className="workspace-main"><header className="workspace-header"><div className="breadcrumb" data-testid="workspace-breadcrumb"><span>RTEQ OS</span><span className="breadcrumb-slash">/</span><span>{crumbLabel}</span></div><div className="header-actions">{portal&&shopPersonal&&<Link className="text-link" to="/portal/assistant" data-testid="portal-chat-open"><Icon name="message" size={18}/>{language==='el'?'Συνομιλία':'Chat'}</Link>}{portal&&!isStaff&&<PortalNotificationBell/>}{!portal&&user.roles.includes('super_admin')&&<AdminSearch key={user.id}/>} {isStaff&&<StaffEventBell/>}<span className="secure-session" data-testid="secure-session"><ShieldCheck size={14}/>{t('security')}</span><LanguageSwitch/><Link to={profilePath} data-testid="header-profile" aria-label={t('profile')}><Avatar user={user} small/></Link></div></header><main className="workspace-content"><Outlet/></main><footer className="workspace-footer" data-testid="workspace-footer">RTEQ Solutions <span>© {new Date().getFullYear()}</span></footer></div>
 </div>;
};
