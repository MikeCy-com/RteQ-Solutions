import React from 'react';
import {BrowserRouter,Link,Routes,Route,Navigate,Outlet,useParams,useLocation} from 'react-router-dom';
import {Toaster} from './components/ui/sonner';
import {AppProvider,useApp} from './context';
import {accountHome,appMode} from './app-mode';
import {CartProvider} from './shop-context';
import {WorkspaceLayout} from './components/Layouts';
import PublicLayoutV2 from './components/PublicLayoutV2';
import ShopCategoryLanding from './pages/ShopCategoryLanding';
import HomeV2,{CatalogV2,LibraryV2,ProductCompareV2,PublicDetailV2,SupportPublic,SearchV2,CartPage,PaymentResult,NotFound,PublicSEO} from './pages/PublicV2';
import {BlogLibrary,BlogCategoryPage} from './pages/BlogPages';
import {ServicesLandingPage,ServiceDetailPage,TrainingPage,EventsPage,EventDetailPage,PartnerCentresPage,LegalPage,ContactLandingPage} from './pages/PublicExpansion';
import AuthPage from './pages/AuthPage';
import CustomerInvitationPage from './pages/CustomerInvitationPage';
import EventRegistration from './pages/EventRegistration';
import MarketingConsentPage from './pages/MarketingConsentPage';
import EventScheduleResponse from './pages/EventScheduleResponse';
import AppointmentRequestPage from './pages/AppointmentRequestPage';
import EmailAccountPage from './pages/EmailAccountPage';
import QuoteResponsePage from './pages/QuoteResponsePage';
import PublicAiAssistant from './pages/PublicAiAssistant';
import AiLegacyRedirect from './components/AiLegacyRedirect';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS} from './ai-paths';
import {AboutPage,RebrandPage} from './pages/CompanyStory';
import './App.css';
// Shared service and order styles have one deterministic order across lazy routes.
import './tuning-order.css';
import './file-processing-visual.css';
import './file-customer-progress.css';
import './components/FileTransferCard.css';
import './components/FileOrderJourney.css';
import './components/ServiceIllustration.css';
import './components/ServiceOverview.css';
import './components/RemoteJourney.css';
import './installed.css';
const NotificationDetail=React.lazy(()=>import('./pages/NotificationDetail'));
const CrmLeads=React.lazy(()=>import('./pages/CrmLeads'));
const Dashboard=React.lazy(()=>import('./pages/Dashboard'));
const Appointments=React.lazy(()=>import('./pages/Appointments'));
const RegistrationReview=React.lazy(()=>import('./pages/RegistrationReview'));
const Customers=React.lazy(()=>import('./pages/Customers'));
const PortalRecords=React.lazy(()=>import('./pages/Customers').then(module=>({default:module.PortalRecords})));
const CustomerDetail=React.lazy(()=>import('./pages/Customer360'));
const SystemStatus=React.lazy(()=>import('./pages/SystemStatus'));
const ShopWorkspace=React.lazy(()=>import('./pages/ShopWorkspace'));
const PersonalShop=React.lazy(()=>import('./pages/PersonalShop'));
const ShopCustomerOrders=React.lazy(()=>import('./pages/ShopCustomerOrders'));
const ShopFavorites=React.lazy(()=>import('./pages/ShopFavorites'));
const BusinessAccount=React.lazy(()=>import('./pages/BusinessAccount'));
const SalesWorkspace=React.lazy(()=>import('./pages/SalesWorkspace'));
const SalesQuotes=React.lazy(()=>import('./pages/SalesQuotes'));
const SalesOrders=React.lazy(()=>import('./pages/SalesOrders'));
const SalesPartners=React.lazy(()=>import('./pages/SalesPartners'));
const PartnerPortal=React.lazy(()=>import('./pages/PartnerPortal'));
const SocialCommerce=React.lazy(()=>import('./pages/SocialCommerce'));
const Support=React.lazy(()=>import('./pages/Support'));
const TicketDetail=React.lazy(()=>import('./pages/SupportTicketDetail'));
const CmsV2=React.lazy(()=>import('./pages/CmsV2'));
const FileServices=React.lazy(()=>import('./pages/FileServices'));
const UnifiedFileOrderDetail=React.lazy(()=>import('./pages/UnifiedFileOrderDetail'));
const WalletPage=React.lazy(()=>import('./pages/Finance'));
const Accounting=React.lazy(()=>import('./pages/Finance').then(module=>({default:module.Accounting})));
const Messages=React.lazy(()=>import('./pages/Messages'));
const Marketing=React.lazy(()=>import('./pages/Management').then(module=>({default:module.Marketing})));
const Reports=React.lazy(()=>import('./pages/Management').then(module=>({default:module.Reports})));
const Settings=React.lazy(()=>import('./pages/Administration'));
const Profile=React.lazy(()=>import('./pages/ProfilePage'));
const RemoteRequests=React.lazy(()=>import('./pages/WorkflowPages').then(module=>({default:module.RemoteRequests})));
const FinancialWorkspace=React.lazy(()=>import('./pages/WorkflowPages').then(module=>({default:module.FinancialWorkspace})));
const AiAssistant=React.lazy(()=>import('./pages/AiAssistant'));
const AiReadiness=React.lazy(()=>import('./pages/AiReadiness'));
const AiKnowledge=React.lazy(()=>import('./pages/AiKnowledge'));
const AiConnectors=React.lazy(()=>import('./pages/AiConnectors'));
const withSEO=(element:React.ReactNode)=><><PublicSEO/>{element}</>;
const LegacyProductsRedirect=()=>{const {pathname,search}=useLocation();return <Navigate to={`${pathname.startsWith('/el')?'/el':''}/shop${search}`} replace/>;};
const LegacyRebrandRedirect=()=>{const{pathname}=useLocation();return <Navigate to={pathname.startsWith('/el')?'/el/our-evolution':'/our-evolution'} replace/>;};
const LegacyTuningOrderRedirect=()=>{const{id}=useParams();return <Navigate to={id?`/workspace/files/${id}`:'/workspace/files'} replace/>;};
const publicRoutes=()=> <>
 <Route index element={<HomeV2/>}/><Route path="products" element={<LegacyProductsRedirect/>}/><Route path="shop" element={<CatalogV2 shop/>}/><Route path="shop/category/:slug" element={<ShopCategoryLanding/>}/><Route path="products/compare" element={<ProductCompareV2/>}/><Route path="products/:slug" element={<PublicDetailV2 kind="products"/>}/><Route path="brands" element={<LibraryV2 kind="brands"/>}/><Route path="brands/:slug" element={<PublicDetailV2 kind="brands"/>}/><Route path="assistant" element={<PublicAiAssistant/>}/>
 <Route path="knowledge" element={<LibraryV2/>}/><Route path="knowledge/:slug" element={<PublicDetailV2 kind="articles"/>}/><Route path="knowledge/category/:slug" element={<LibraryV2/>}/><Route path="training" element={<TrainingPage/>}/><Route path="training/:slug" element={<PublicDetailV2 kind="training"/>}/><Route path="events" element={<EventsPage/>}/><Route path="events/:slug" element={<EventDetailPage/>}/><Route path="events/:slug/register" element={<EventRegistration/>}/><Route path="events/schedule-response" element={<EventScheduleResponse/>}/><Route path="marketing/consent" element={<MarketingConsentPage mode="confirm"/>}/><Route path="marketing/unsubscribe" element={<MarketingConsentPage mode="unsubscribe"/>}/><Route path="appointments/request" element={<AppointmentRequestPage/>}/><Route path="blog" element={<BlogLibrary/>}/><Route path="blog/category/:slug" element={<BlogCategoryPage/>}/><Route path="blog/:slug" element={<PublicDetailV2 kind="blog_posts"/>}/>
 <Route path="partners" element={<Navigate to="/partner-centres" replace/>}/><Route path="partner-centres" element={<PartnerCentresPage/>}/><Route path="services" element={<ServicesLandingPage/>}/><Route path="services/:serviceSlug" element={<ServiceDetailPage/>}/><Route path="support" element={<SupportPublic/>}/><Route path="company" element={<AboutPage/>}/><Route path="our-evolution" element={<RebrandPage/>}/><Route path="rebrand" element={<LegacyRebrandRedirect/>}/><Route path="contact" element={<ContactLandingPage/>}/><Route path="privacy-policy" element={<LegalPage/>}/><Route path="terms-and-conditions" element={<LegalPage/>}/><Route path="refund-returns" element={<LegalPage/>}/><Route path="rights-reserved" element={<LegalPage/>}/><Route path="pages/:slug" element={<PublicDetailV2 kind="pages"/>}/><Route path="search" element={<SearchV2/>}/><Route path="cart" element={<CartPage/>}/><Route path="*" element={<NotFound/>}/>
 </>;
function AccountStart(){
 const {user,loading}=useApp();
 return loading?null:<Navigate replace to={accountHome(user)}/>;
}

function WebsiteEntry(){
 const {pathname,search,hash}=useLocation();
 const {user,language}=useApp();
 if(!appMode)return <PublicLayoutV2/>;
 // Keep standalone sign-in and account pages separate from the public site.
 const path=pathname.replace(/^\/(?:el|en)(?=\/|$)/i,'').replace(/\/+$/,'');
 if(!path)return <AccountStart/>;
 if(/^\/(?:events\/[^/]+\/register|events\/schedule-response|marketing\/(?:consent|unsubscribe)|appointments\/request)$/.test(path))return <Outlet/>;
 if(path==='/assistant'||path==='/support'){
  if(!user)return <AccountStart/>;
  const staff=accountHome(user)==='/workspace';
  const base=staff?'/workspace':'/portal';
  return <Navigate replace to={base+(path==='/assistant'?(staff?'/messages':'/assistant'):'/support')}/>;
 }
 if(/^\/(?:workspace|portal|app)(\/|$)/i.test(path))return <AccountStart/>;
 const el=language==='el';
 const website=new URL(window.location.origin);
 website.pathname=pathname;website.search=search;website.hash=hash;
 return <main className="rq-external">
  <img src="/brand/rteq-icon.svg" alt="RteQ" width="64" height="64"/>
  <h1>{el?'Σύνδεσμος ιστοσελίδας':'Website link'}</h1>
  <a className="btn primary" target="_blank" rel="noopener noreferrer" href={website.href}>{el?'Άνοιγμα σε πρόγραμμα περιήγησης':'Open in browser'}</a>
  <Link to={accountHome(user)} replace>{el?'Επιστροφή στο RteQ':'Back to RteQ'}</Link>
 </main>;
}

export default function AppRouter(){return <BrowserRouter><AppProvider><CartProvider><React.Suspense fallback={<div role="status" className="page-loading">RTEQ · Loading…</div>}><Routes>
 <Route path="/app" element={<AccountStart/>}/>
 <Route path="/" element={<WebsiteEntry/>}>{publicRoutes()}</Route><Route path="/el" element={<WebsiteEntry/>}>{publicRoutes()}</Route>
 <Route path="/customer-invitation" element={<CustomerInvitationPage/>}/><Route path="/login" element={<AuthPage key="login"/>}/><Route path="/register" element={<AuthPage mode="register" key="register"/>}/><Route path="/setup" element={<AuthPage mode="setup" key="setup"/>}/><Route path="/verify-email" element={<EmailAccountPage mode="verify"/>}/><Route path="/password-reset" element={<EmailAccountPage mode="reset"/>}/><Route path="/quote-response" element={<QuoteResponsePage/>}/><Route path="/payment/success" element={<PaymentResult/>}/>
 <Route path="/workspace/ai/*" element={<AiLegacyRedirect/>}/>
 <Route path="/workspace/shop/:section?" element={<WorkspaceLayout/>}><Route index element={<ShopWorkspace/>}/></Route>
 <Route path="/workspace/sales" element={<WorkspaceLayout/>}><Route index element={<SalesWorkspace/>}/><Route path="quotes" element={<SalesQuotes/>}/><Route path="orders" element={<SalesOrders/>}/><Route path="social" element={<Navigate to="/workspace/marketing/social" replace/>}/><Route path="partners" element={<SalesPartners/>}/></Route>
 <Route path="/workspace/pos" element={<Navigate to="/workspace/settings?tab=integrations&integration=pos" replace/>}/>
 <Route path={AI_ADMIN_ROOT} element={<WorkspaceLayout/>}><Route index element={<AiAssistant/>}/><Route path="readiness" element={<AiReadiness/>}/><Route path="knowledge" element={<Navigate to="/workspace/knowledge" replace/>}/><Route path="providers" element={<Navigate to={AI_PROVIDER_SETTINGS} replace/>}/><Route path="settings" element={<Navigate to={AI_PROVIDER_SETTINGS} replace/>}/><Route path="connectors" element={<AiConnectors/>}/></Route>
 <Route path="/portal/assistant" element={<WorkspaceLayout/>}><Route index element={<Messages/>}/><Route path="readiness" element={<AiReadiness/>}/></Route>
 <Route path="/workspace" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="status" element={<SystemStatus/>}/><Route path="profile" element={<Profile/>}/><Route path="customers" element={<Customers/>}/><Route path="notifications" element={<NotificationDetail/>}/><Route path="registrations" element={<RegistrationReview/>}/><Route path="registrations/:id" element={<RegistrationReview/>}/><Route path="crm/leads" element={<CrmLeads/>}/><Route path="customers/:id" element={<CustomerDetail/>}/><Route path="support" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="appointments" element={<Appointments/>}/><Route path="remote" element={<RemoteRequests/>}/><Route path="files" element={<FileServices/>}/><Route path="files/services" element={<FileServices/>}/><Route path="files/read-methods" element={<FileServices/>}/><Route path="files/winols" element={<FileServices/>}/><Route path="files/vehicles" element={<FileServices/>}/><Route path="files/:id" element={<UnifiedFileOrderDetail/>}/><Route path="tuning" element={<Navigate to="/workspace/files" replace/>}/><Route path="tuning/:id" element={<LegacyTuningOrderRedirect/>}/><Route path="accounting" element={<FinancialWorkspace/>}/><Route path="payments" element={<Navigate to="/workspace/settings?tab=payments" replace/>}/><Route path="messages" element={<Messages/>}/><Route path="cms" element={<CmsV2/>}/><Route path="marketing" element={<Marketing/>}/><Route path="marketing/shop" element={<Navigate to="/workspace/settings?tab=customer_shop" replace/>}/><Route path="marketing/social" element={<SocialCommerce/>}/><Route path="knowledge" element={<AiKnowledge/>}/><Route path="reports" element={<Reports/>}/><Route path="dealer-access" element={<Navigate to="/workspace/settings?tab=dealer_access" replace/>}/><Route path="settings" element={<Settings/>}/></Route>
 <Route path="/portal" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="status" element={<SystemStatus/>}/><Route path="partner" element={<PartnerPortal/>}/><Route path="vehicles" element={<PortalRecords key="vehicles" kind="vehicles"/>}/><Route path="tools" element={<PortalRecords key="tools" kind="tools"/>}/><Route path="devices" element={<PortalRecords key="devices" kind="devices"/>}/><Route path="support" element={<Support/>}/><Route path="support/new" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="remote" element={<RemoteRequests/>}/><Route path="files" element={<FileServices/>}/><Route path="files/services" element={<FileServices/>}/><Route path="files/:id" element={<UnifiedFileOrderDetail/>}/><Route path="shop" element={<PersonalShop/>}/><Route path="shop/cart" element={<CartPage/>}/><Route path="shop/products/:slug" element={<PublicDetailV2 kind="products"/>}/><Route path="shop/orders" element={<ShopCustomerOrders/>}/><Route path="shop/favorites" element={<ShopFavorites/>}/><Route path="business" element={<BusinessAccount/>}/><Route path="business/pending" element={<BusinessAccount/>}/><Route path="wallet" element={<WalletPage/>}/><Route path="invoices" element={<Accounting portal/>}/><Route path="messages" element={<Messages/>}/><Route path="knowledge" element={<AiKnowledge/>}/><Route path="profile" element={<Profile/>}/></Route>
 </Routes></React.Suspense><Toaster position="bottom-right" richColors/></CartProvider></AppProvider></BrowserRouter>;}
