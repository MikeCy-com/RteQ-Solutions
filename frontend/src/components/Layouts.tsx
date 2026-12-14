import SystemIndicator,{StatusProvider} from './SystemIndicator';
import AdminSearch from './AdminSearch';
import React,{useEffect,useRef,useState} from 'react';
import {NavLink,Link,useLocation,Navigate} from 'react-router-dom';
import {WorkspaceOutlet as Outlet} from './WorkspacePageBoundary';
import {ArrowUpRight,Menu,X,LogOut,Globe2,Store,Home,Files,MessageCircle,MoreHorizontal} from 'lucide-react';
import {useApp} from '../context';
import {appMode,portalHome,staffAccount} from '../app-mode';
import {Icon} from './Elements';
import InstallRteQ from './InstallRteQ';
import StaffEventBell from './StaffEventBell';
import PortalNotificationBell from './PortalNotificationBell';
import './RteqWorkspacePolish.css';
import {buildWorkspaceNavigation} from '../workspace-navigation';
import {withPortalSettings,portalMobileTabs,portalTabActive} from '../portal-navigation';
import '../workspace-navigation.css';
import './portal-mobile-navigation.css';

export const LanguageSwitch=()=>{const{language,setLanguage}=useApp();return <div className="language-switch" data-testid="language-switch"><button data-testid="language-en" className={language==='en'?'selected':''} onClick={()=>setLanguage('en')}>EN</button><span>/</span><button data-testid="language-el" className={language==='el'?'selected':''} onClick={()=>setLanguage('el')}>ΕΛ</button></div>;};
const Branding=({to,onClick}:{to:string;onClick:()=>void})=>{const{config,language}=useApp();return <Link data-testid="brand-home-link" className="brand" to={to} onClick={onClick} aria-label={language==='el'?'Αρχική λογαριασμού':'Account home'}><img src={config.brand.logo && config.brand.logo!=="/brand/logo.png"?config.brand.logo:"/brand/rteq-logo.svg"} alt={config.brand.name} data-testid="brand-logo"/><span>AUTOMOTIVE SOLUTIONS</span></Link>;};
const Avatar=({user,small=false}:{user:any;small?:boolean})=><span className={`avatar ${small?'avatar-small':''}`}>{user.avatar_url?<img src={user.avatar_url} alt=""/>:(user.name||'R').trim().split(/\s+/).map((x:string)=>x[0]).slice(0,small?1:2).join('')}</span>;
const tabIcons:any={home:Home,shop:Store,files:Files,assistant:MessageCircle};

export const WorkspaceLayout=()=>{
 const{config,user,loading,t,signOut,error,language}=useApp();
 const[open,setOpen]=useState(false);
 const[mobile,setMobile]=useState(()=>typeof window!=='undefined'&&Boolean(window.matchMedia?.('(max-width: 900px)').matches));
 const menuRef=useRef<HTMLElement>(null),moreRef=useRef<HTMLButtonElement>(null);
 const location=useLocation(),portal=location.pathname.startsWith('/portal');
 useEffect(()=>{
  const media=window.matchMedia?.('(max-width: 900px)');
  if(!media)return;
  const change=()=>{setMobile(media.matches);if(!media.matches)setOpen(false);};
  change();media.addEventListener('change',change);
  return()=>media.removeEventListener('change',change);
 },[]);
 useEffect(()=>{setOpen(false);},[location.pathname,location.search]);
 useEffect(()=>{
  if(!portal||!mobile||!open)return;
  const previous=document.body.style.overflow;
  const returnFocus=moreRef.current;
  document.body.style.overflow='hidden';
  const menu=menuRef.current;
  const focusable=()=>Array.from(menu?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),[tabindex="0"]')||[]).filter(node=>node.getClientRects().length>0);
  focusable()[0]?.focus();
  const key=(event:KeyboardEvent)=>{
   if(event.key==='Escape'){event.preventDefault();setOpen(false);}
   if(event.key==='Tab'){
    const nodes=focusable(),first=nodes[0],last=nodes[nodes.length-1];
    if(!first){event.preventDefault();return;}
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
   }
  };
  document.addEventListener('keydown',key);
  return()=>{document.body.style.overflow=previous;document.removeEventListener('keydown',key);returnFocus?.focus();};
 },[portal,mobile,open]);
 if(loading)return <div className="boot-screen"><span className="loader"/></div>;
 if(!user)return <Navigate to="/login" replace state={{from:location.pathname}}/>;
 const isStaff=staffAccount(user);
 if(!portal&&!isStaff)return <Navigate to={portalHome(user)} replace/>;
 const limited=user.account_type==='individual'||(user.account_type==='business'&&user.business_approval_state!=='approved');
 const shopping=['/portal/status','/portal','/portal/shop','/portal/shop/cart','/portal/shop/orders','/portal/shop/favorites','/portal/assistant','/portal/profile'].includes(location.pathname)||/^\/portal\/shop\/products\/[^/]+$/.test(location.pathname);
 if(portal&&limited&&!shopping&&!(user.account_type==='individual'&&location.pathname==='/portal/invoices')&&
    !(user.account_type==='business'&&location.pathname==='/portal/business/pending'))return <Navigate to="/portal" replace/>;
 const profilePath=portal?'/portal/profile':'/workspace/profile';
 const configuredNav=portal?config.portal_nav:config.admin_nav;
 const navigation=buildWorkspaceNavigation(configuredNav,user.permissions,portal);
 const shopPersonal=user.roles.some((role:string)=>['customer','dealer'].includes(role));
 const baseNav=portal?[...navigation.items.filter((item:any)=>item.id!=='knowledge'&&item.id!=='shop_orders'&&!['/portal/profile','/portal/knowledge','/portal/assistant','/portal/messages'].includes(item.path)&&(!limited||['overview'].includes(item.id)||(user.account_type==='individual'&&item.path==='/portal/invoices'))),...(user.account_type==='business'&&user.business_approval_state==='approved'?[{id:'business_dashboard',label_key:'business',path:'/portal/business',icon:'building',visible:true}]:[])]:navigation.items;
 const nav=portal&&!isStaff?withPortalSettings(baseNav):baseNav;
 const tabs=portalMobileTabs(nav,{shop:shopPersonal&&!isStaff,assistant:shopPersonal,home:portalHome(user)});
 const allNav=[...nav,...navigation.accountingChildren,...navigation.marketingChildren];
 const active=allNav.find((n:any)=>location.pathname===n.path)||allNav.filter((n:any)=>location.pathname.startsWith(n.path+'/')).sort((a:any,b:any)=>b.path.length-a.path.length)[0];
 const pageLabel=location.pathname===profilePath?'profile':active?.label_key||(location.pathname.startsWith('/workspace/pos')?'pos':'workspace');
 const navigationLabel=(item:any)=>item.id==='portal_settings'?(language==='el'?'Ρυθμίσεις':'Settings'):portal&&item.path==='/portal/vehicles'?(language==='el'?'Το γκαράζ μου':'My Garage'):item.id==='business_dashboard'?(language==='el'?'Επιχείρηση':'Business'):!portal&&item.id==='settings'?(language==='el'?'Διαχείριση':'Administration'):!portal&&item.id==='sales'?(language==='el'?'Άμεσες πωλήσεις':'Direct Sales'):!portal&&item.id==='crm_leads'?(language==='el'?'CRM · Επαφές & Υποψήφιοι':'CRM · Leads & Contacts'):t(item.label_key);
 const tabLabel=(id:string)=>({home:language==='el'?'Αρχική':'Home',shop:language==='el'?'Κατάστημα':'Shop',files:language==='el'?'Αρχεία':'Files',assistant:language==='el'?'Βοηθός':'Assistant'} as Record<string,string>)[id];
 const crumbLabel=['/portal/status','/workspace/status'].includes(location.pathname)?(language==='el'?'Κατάσταση συστήματος':'System status'):location.pathname==='/portal/shop'||location.pathname.startsWith('/portal/shop/products/')||location.pathname==='/portal/shop/cart'?(language==='el'?'Το κατάστημά μου':'My shop'):location.pathname===profilePath?t('profile'):active?navigationLabel(active):t(pageLabel);
 return <StatusProvider key={JSON.stringify([user.id,user.roles,user.permissions,user.customer_ids,user.account_type,user.business_approval_state])}><div className={`workspace-shell${portal?' portal-workspace':''}`}>
  {!portal&&<button data-testid="workspace-mobile-menu" className="mobile-menu-button" aria-expanded={open} aria-controls="rteq-account-menu" aria-label={t(open?'close':'menu')} onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>}
  {open&&<button className="sidebar-scrim" data-testid="workspace-menu-overlay" aria-label={t('close')} onClick={()=>setOpen(false)}/>}
  <aside ref={menuRef} id="rteq-account-menu" className={`workspace-sidebar ${open?'is-open':''}`} role={portal&&mobile&&open?'dialog':undefined} aria-modal={portal&&mobile&&open?true:undefined} aria-label={portal&&mobile?(language==='el'?'Περισσότερα':'More'):undefined}>
   {portal&&<button className="portal-menu-close" onClick={()=>setOpen(false)} aria-label={t('close')}><X size={21}/></button>}
   <Branding to={portal?portalHome(user):'/workspace'} onClick={()=>setOpen(false)}/>
   <Link to={profilePath} className="workspace-user workspace-user-link" data-testid="sidebar-profile" onClick={()=>setOpen(false)} aria-label={t('profile')}><Avatar user={user}/><div><strong data-testid="sidebar-user-name">{user.name}</strong><small data-testid="sidebar-user-role">{user.roles[0].replaceAll('_',' ')}</small></div><span className="online-dot"/></Link>
   <span className="nav-eyebrow">{portal?t('portal'):t('workspace')}</span><nav aria-label={portal?(language==='el'?'Λογαριασμός':'Account'):undefined}>{nav.map((n:any)=>n.id==='accounting'?<div className="workspace-nav-group" key={n.id} data-testid="workspace-nav-group-accounting">{n.canNavigate===false?<span className="workspace-nav-parent disabled" data-testid="workspace-nav-accounting"><Icon name={n.icon}/><span>{navigationLabel(n)}</span></span>:<NavLink className="workspace-nav-parent" end={n.path==='/workspace'} to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>}{navigation.accountingChildren.length>0&&<div className="workspace-nav-children">{navigation.accountingChildren.map((child:any)=><NavLink key={child.id} end to={child.path} data-testid={`workspace-nav-${child.id}`} onClick={()=>setOpen(false)}><span>{child.id==='sales'?(language==='el'?'Άμεσες πωλήσεις':'Direct Sales'):t(child.label_key)}</span></NavLink>)}</div>}</div>:n.id==='marketing'?<div className="workspace-nav-group" key={n.id} data-testid="workspace-nav-group-marketing">{n.canNavigate===false?<span className="workspace-nav-parent disabled" data-testid="workspace-nav-marketing"><Icon name={n.icon}/><span>{navigationLabel(n)}</span></span>:<NavLink className="workspace-nav-parent" end to={n.path} data-testid={`workspace-nav-${n.id}`} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>}{navigation.marketingChildren.length>0&&<div className="workspace-nav-children">{navigation.marketingChildren.map((child:any)=><NavLink key={child.id} end to={child.path} data-testid={`workspace-nav-${child.id}`} onClick={()=>setOpen(false)}><span>{child.id==='social_commerce'?(language==='el'?'Κοινωνικό εμπόριο':'Social Commerce'):t(child.label_key)}</span></NavLink>)}</div>}</div>:<NavLink key={n.id} end={n.path==='/workspace'||n.path==='/portal'} to={n.path} data-testid={n.id==='portal_settings'?'portal-settings-link':`workspace-nav-${n.id}`} className={n.id==='portal_settings'?'portal-settings-item':undefined} onClick={()=>setOpen(false)}><Icon name={n.icon}/><span>{navigationLabel(n)}</span></NavLink>)}</nav>
   <div className="workspace-sidebar-bottom">{!appMode&&<InstallRteQ el={language==='el'}/>}{isStaff&&<Link data-testid="workspace-switch" to={portal?'/workspace':'/portal'}><Icon name="layout"/>{portal?t('workspace'):t('portal')}<ArrowUpRight size={15}/></Link>}{portal&&!isStaff&&shopPersonal?<Link data-testid="portal-shop-link" to="/portal/shop" onClick={()=>setOpen(false)}><Store size={17}/>{language==='el'?'Το κατάστημά μου':'My shop'}<ArrowUpRight size={15}/></Link>:!appMode&&<Link data-testid="workspace-view-website" to="/" target="_blank" rel="noopener noreferrer"><Globe2 size={17}/>{t('preview')}<ArrowUpRight size={15}/></Link>}<button data-testid="workspace-logout" onClick={()=>signOut().catch(error)}><LogOut size={17}/>{t('logout')}</button><span className="workspace-version">RTEQ OS <span>{portal?'PORTAL':'WORKSPACE'}</span></span></div>
  </aside>
  <div className="workspace-main" aria-hidden={portal&&mobile&&open?true:undefined}><header className="workspace-header">
   {portal&&<Link className="portal-mobile-profile" to={profilePath} data-testid="portal-mobile-profile" aria-label={t('profile')}><Avatar user={user} small/><span><small>{language==='el'?'Ο λογαριασμός μου':'My account'}</small><strong>{user.name}</strong></span></Link>}
   <div className="breadcrumb" data-testid="workspace-breadcrumb"><span>RTEQ OS</span><span className="breadcrumb-slash">/</span><span>{crumbLabel}</span></div><div className="header-actions">{portal&&shopPersonal&&<Link className="text-link" to="/portal/assistant" data-testid="portal-chat-open"><Icon name="message" size={18}/>{language==='el'?'Βοηθός RTEQ':'RTEQ Assistant'}</Link>}{portal&&!isStaff&&<PortalNotificationBell/>}{!portal&&user.roles.includes('super_admin')&&<AdminSearch key={user.id}/>} {isStaff&&<StaffEventBell/>}<SystemIndicator portal={portal}/><LanguageSwitch/><Link to={profilePath} data-testid="header-profile" aria-label={t('profile')}><Avatar user={user} small/></Link></div></header><main className="workspace-content"><Outlet/></main><footer className="workspace-footer" data-testid="workspace-footer">RTEQ Solutions <span>© {new Date().getFullYear()}</span></footer></div>
  {portal&&<nav className="portal-bottom-nav" aria-label={language==='el'?'Κύρια πλοήγηση':'Main navigation'} data-testid="portal-bottom-nav">{tabs.map((tab:any)=>{const Glyph=tabIcons[tab.id];const selected=portalTabActive(tab,location.pathname);return <Link key={tab.id} to={tab.path} onClick={()=>setOpen(false)} className={selected&&!open?'is-current':''} aria-current={selected&&!open?'page':undefined} data-testid={`portal-tab-${tab.id}`}><Glyph size={22} aria-hidden="true"/><span>{tabLabel(tab.id)}</span></Link>;})}<button ref={moreRef} data-testid="workspace-mobile-menu" aria-label={language==='el'?'Περισσότερα':'More'} aria-expanded={open} aria-controls="rteq-account-menu" aria-haspopup="dialog" className={open||!tabs.some((tab:any)=>portalTabActive(tab,location.pathname))?'is-current':''} onClick={()=>setOpen(!open)}><MoreHorizontal size={22} aria-hidden="true"/><span>{language==='el'?'Περισσότερα':'More'}</span></button></nav>}
 </div></StatusProvider>;
};
