import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {WorkspaceLayout} from './Layouts';

let mockLocation,mockApp,root,node,media,listeners;
jest.mock('../context',()=>({useApp:()=>mockApp}));
jest.mock('../app-mode',()=>({appMode:false,portalHome:()=>'/portal',staffAccount:user=>user.roles.some(role=>!['customer','dealer'].includes(role))}));
jest.mock('react-router-dom',()=>{
 const React=require('react');
 const Anchor=({to,end,children,onClick,...props})=>React.createElement('a',{href:to,...props,onClick:event=>{event.preventDefault();onClick?.(event);}},children);
 return {Link:Anchor,NavLink:Anchor,useLocation:()=>mockLocation,Navigate:()=>null};
});
jest.mock('./SystemIndicator',()=>({__esModule:true,default:()=>null,StatusProvider:({children})=>children}));
jest.mock('./AdminSearch',()=>()=>null);
jest.mock('./InstallRteQ',()=>()=>null);
jest.mock('./StaffEventBell',()=>()=>null);
jest.mock('./PortalNotificationBell',()=>()=>null);
jest.mock('./WorkspacePageBoundary',()=>({WorkspaceOutlet:()=>null}));
jest.mock('./Elements',()=>({Icon:({name})=><svg data-icon={name}/> }));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const find=id=>node.querySelector(`[data-testid="${id}"]`);
const render=()=>act(async()=>root.render(<WorkspaceLayout/>));
beforeEach(()=>{
 mockLocation={pathname:'/portal',search:''};
 mockApp={loading:false,language:'en',setLanguage:jest.fn(),t:key=>key,signOut:jest.fn().mockResolvedValue(),error:jest.fn(),
  user:{id:'customer',name:'Example Workshop',roles:['customer'],permissions:['self.read','self.write'],account_type:'business',business_approval_state:'approved'},
  config:{brand:{name:'RTEQ'},admin_nav:[],portal_nav:[
   {id:'overview',path:'/portal',label_key:'overview',icon:'home'},
   {id:'shop',path:'/portal/shop',label_key:'shop',icon:'store'},
   {id:'files',path:'/portal/files',label_key:'files',icon:'file'},
   {id:'invoices',path:'/portal/invoices',label_key:'invoices',icon:'receipt'},
  ]}};
 listeners=new Set();media={matches:true,addEventListener:(_event,callback)=>listeners.add(callback),removeEventListener:(_event,callback)=>listeners.delete(callback)};
 Object.defineProperty(window,'matchMedia',{configurable:true,value:()=>media});
 jest.spyOn(HTMLElement.prototype,'getClientRects').mockReturnValue([{width:100,height:44}]);
 node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
});
afterEach(async()=>{await act(async()=>root.unmount());node.remove();jest.restoreAllMocks();document.body.style.overflow='';});

test('Settings is a normal icon-first navigation row immediately after Invoices, not in the footer',async()=>{
 await render();
 const settings=find('portal-settings-link');
 expect(settings.previousElementSibling).toBe(find('workspace-nav-invoices'));
 expect(settings.parentElement.tagName).toBe('NAV');
 expect(settings.getAttribute('href')).toBe('/portal/profile?tab=personal_details');
 expect(settings.firstElementChild.tagName.toLowerCase()).toBe('svg');
 expect(settings.lastElementChild.textContent).toBe('Settings');
 expect(node.querySelector('.workspace-sidebar-bottom [data-testid="portal-settings-link"]')).toBeNull();
 expect(node.querySelectorAll('[data-testid="portal-settings-link"]')).toHaveLength(1);
});
test('Customer mobile web keeps a top-left hamburger and does not render native bottom tabs or profile shortcut',async()=>{
 await render();
 const menu=find('portal-web-mobile-menu');
 expect(menu.closest('header')).not.toBeNull();
 expect(menu.getAttribute('aria-controls')).toBe('rteq-account-menu');
 expect(find('portal-mobile-profile')).toBeNull();
 expect(find('header-profile')).toBeNull();
 expect(find('sidebar-profile')).not.toBeNull();
 expect(find('portal-bottom-nav')).toBeNull();
 expect(find('workspace-mobile-menu')).toBeNull();
 expect(find('workspace-nav-shop').textContent).toBe('My Shop');
});
test('Mobile hamburger opens the full-height account drawer; X and Escape restore focus and scrolling',async()=>{
 document.body.style.overflow='auto';await render();
 const trigger=find('portal-web-mobile-menu');
 await act(async()=>trigger.click());
 const menu=node.querySelector('#rteq-account-menu');
 expect(menu.getAttribute('role')).toBe('dialog');expect(menu.getAttribute('aria-modal')).toBe('true');
 expect(document.body.style.overflow).toBe('hidden');
 expect(node.querySelector('.workspace-main').getAttribute('aria-hidden')).toBe('true');
 expect(document.activeElement).toBe(find('portal-menu-close'));
 await act(async()=>find('portal-menu-close').click());
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 expect(document.activeElement).toBe(trigger);
 expect(document.body.style.overflow).toBe('auto');
 await act(async()=>trigger.click());
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 expect(document.activeElement).toBe(trigger);
 expect(document.body.style.overflow).toBe('auto');
});
test('Route changes and desktop resizing close the mobile drawer without leaving scroll locked',async()=>{
 await render();
 const trigger=find('portal-web-mobile-menu');
 await act(async()=>trigger.click());
 mockLocation={pathname:'/portal/shop',search:''};await render();
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 expect(document.body.style.overflow).toBe('');
 await act(async()=>trigger.click());
 await act(async()=>{media.matches=false;listeners.forEach(callback=>callback());});
 expect(trigger.getAttribute('aria-expanded')).toBe('false');
 expect(document.body.style.overflow).toBe('');
});
test('My Shop is the customer-facing Shop label in the account navigation',async()=>{
 mockLocation={pathname:'/portal/shop',search:''};await render();
 expect(find('workspace-nav-shop').textContent).toBe('My Shop');
 expect(find('portal-shop-link').textContent).toContain('My Shop');
 expect(find('workspace-breadcrumb').textContent).toContain('My Shop');
});
test('Limited accounts retain Settings and invoices but not business Files shortcuts',async()=>{
 mockApp.user.account_type='individual';await render();
 expect(find('workspace-nav-files')).toBeNull();
 expect(find('portal-settings-link').previousElementSibling).toBe(find('workspace-nav-invoices'));
});
test('Staff workspace keeps its existing navigation rather than customer mobile chrome',async()=>{
 mockApp.user.roles=['admin'];mockLocation.pathname='/workspace';await render();
 expect(find('portal-bottom-nav')).toBeNull();expect(find('portal-mobile-profile')).toBeNull();
 expect(find('header-profile')).toBeNull();expect(find('sidebar-profile')).not.toBeNull();
 expect(find('portal-web-mobile-menu')).toBeNull();
 expect(find('workspace-mobile-menu').className).toBe('mobile-menu-button');
});
