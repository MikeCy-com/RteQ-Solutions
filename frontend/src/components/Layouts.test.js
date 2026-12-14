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
test('Mobile profile occupies the header and the menu control belongs to the bottom bar',async()=>{
 await render();
 expect(find('portal-mobile-profile').closest('header')).not.toBeNull();
 expect(find('portal-mobile-profile').getAttribute('href')).toBe('/portal/profile');
 expect(find('workspace-mobile-menu').closest('nav')).toBe(find('portal-bottom-nav'));
 expect(node.querySelector('.mobile-menu-button')).toBeNull();
 expect([...find('portal-bottom-nav').children].map(item=>item.textContent)).toEqual(['Home','Shop','Files','Assistant','More']);
});
test('More is a keyboard-contained dialog; Escape restores focus and page scrolling',async()=>{
 document.body.style.overflow='auto';await render();
 const more=find('workspace-mobile-menu');await act(async()=>more.click());
 const menu=node.querySelector('#rteq-account-menu');
 expect(menu.getAttribute('role')).toBe('dialog');expect(menu.getAttribute('aria-modal')).toBe('true');
 expect(document.body.style.overflow).toBe('hidden');expect(document.activeElement).toBe(node.querySelector('.portal-menu-close'));
 expect(node.querySelector('.workspace-main').getAttribute('aria-hidden')).toBe('true');
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',shiftKey:true,bubbles:true,cancelable:true})));
 expect(document.activeElement).toBe(find('workspace-logout'));
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true})));
 expect(document.activeElement).toBe(node.querySelector('.portal-menu-close'));
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
 expect(more.getAttribute('aria-expanded')).toBe('false');expect(document.activeElement).toBe(more);
 expect(document.body.style.overflow).toBe('auto');
});
test('Navigation and resizing close More without leaving scroll locked',async()=>{
 await render();await act(async()=>find('workspace-mobile-menu').click());
 mockLocation={pathname:'/portal/shop',search:''};await render();
 expect(find('workspace-mobile-menu').getAttribute('aria-expanded')).toBe('false');
 expect(find('portal-tab-shop').getAttribute('aria-current')).toBe('page');
 await act(async()=>find('workspace-mobile-menu').click());
 await act(async()=>{media.matches=false;listeners.forEach(callback=>callback());});
 expect(find('workspace-mobile-menu').getAttribute('aria-expanded')).toBe('false');
 expect(document.body.style.overflow).toBe('');
});
test('Limited accounts retain Settings and invoices but not business Files shortcuts',async()=>{
 mockApp.user.account_type='individual';await render();
 expect(find('portal-tab-files')).toBeNull();expect(find('workspace-nav-files')).toBeNull();
 expect(find('portal-settings-link').previousElementSibling).toBe(find('workspace-nav-invoices'));
});
test('Staff workspace keeps its existing navigation rather than customer mobile chrome',async()=>{
 mockApp.user.roles=['admin'];mockLocation.pathname='/workspace';await render();
 expect(find('portal-bottom-nav')).toBeNull();expect(find('portal-mobile-profile')).toBeNull();
 expect(find('workspace-mobile-menu').className).toBe('mobile-menu-button');
});
