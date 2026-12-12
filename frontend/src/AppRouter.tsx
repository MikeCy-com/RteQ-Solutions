import NotificationDetail from './pages/NotificationDetail';
import React from 'react';
import {BrowserRouter,Routes,Route,Navigate,useParams,useLocation} from 'react-router-dom';
import {Toaster} from './components/ui/sonner';
import {AppProvider} from './context';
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
import CrmLeads from './pages/CrmLeads';
import EmailAccountPage from './pages/EmailAccountPage';
import QuoteResponsePage from './pages/QuoteResponsePage';
import Dashboard from './pages/Dashboard';
import Appointments from './pages/Appointments';
import RegistrationReview from './pages/RegistrationReview';
import Customers,{PortalRecords} from './pages/Customers';
import CustomerDetail from './pages/Customer360';
import ShopWorkspace from './pages/ShopWorkspace';
import ShopCustomerOrders from './pages/ShopCustomerOrders';
import ShopFavorites from './pages/ShopFavorites';
import BusinessAccount from './pages/BusinessAccount';
import SalesWorkspace from './pages/SalesWorkspace';
import SalesQuotes from './pages/SalesQuotes';
import SalesOrders from './pages/SalesOrders';
import SalesPartners from './pages/SalesPartners';
import PartnerPortal from './pages/PartnerPortal';
import SocialCommerce from './pages/SocialCommerce';
import Support from './pages/Support';
import TicketDetail from './pages/SupportTicketDetail';
import CmsV2 from './pages/CmsV2';
import FileServices from './pages/FileServices';
import UnifiedFileOrderDetail from './pages/UnifiedFileOrderDetail';
import WalletPage,{Accounting} from './pages/Finance';
import Messages from './pages/Messages';
import {Marketing,Reports} from './pages/Management';
import Settings from './pages/Administration';
import Profile from './pages/ProfilePage';
import {RemoteRequests,PaymentsAdmin,FinancialWorkspace} from './pages/WorkflowPages';
import AiAssistant from './pages/AiAssistant';
import AiReadiness from './pages/AiReadiness';
import AiKnowledge from './pages/AiKnowledge';
import AiConnectors from './pages/AiConnectors';
import PublicAiAssistant from './pages/PublicAiAssistant';
import AiLegacyRedirect from './components/AiLegacyRedirect';
import {AI_ADMIN_ROOT,AI_PROVIDER_SETTINGS} from './ai-paths';
import {AboutPage,RebrandPage} from './pages/CompanyStory';
import './App.css';
const withSEO=(element:React.ReactNode)=><><PublicSEO/>{element}</>;
const LegacyProductsRedirect=()=>{const {pathname,search}=useLocation();return <Navigate to={`${pathname.startsWith('/el')?'/el':''}/shop${search}`} replace/>;};
const LegacyRebrandRedirect=()=>{const{pathname}=useLocation();return <Navigate to={pathname.startsWith('/el')?'/el/our-evolution':'/our-evolution'} replace/>;};
const LegacyTuningOrderRedirect=()=>{const{id}=useParams();return <Navigate to={id?`/workspace/files/${id}`:'/workspace/files'} replace/>;};
const publicRoutes=()=> <>
 <Route index element={<HomeV2/>}/><Route path="products" element={<LegacyProductsRedirect/>}/><Route path="shop" element={<CatalogV2 shop/>}/><Route path="shop/category/:slug" element={<ShopCategoryLanding/>}/><Route path="products/compare" element={<ProductCompareV2/>}/><Route path="products/:slug" element={<PublicDetailV2 kind="products"/>}/><Route path="brands" element={<LibraryV2 kind="brands"/>}/><Route path="brands/:slug" element={<PublicDetailV2 kind="brands"/>}/><Route path="assistant" element={<PublicAiAssistant/>}/>
 <Route path="knowledge" element={<LibraryV2/>}/><Route path="knowledge/:slug" element={<PublicDetailV2 kind="articles"/>}/><Route path="knowledge/category/:slug" element={<LibraryV2/>}/><Route path="training" element={<TrainingPage/>}/><Route path="training/:slug" element={<PublicDetailV2 kind="training"/>}/><Route path="events" element={<EventsPage/>}/><Route path="events/:slug" element={<EventDetailPage/>}/><Route path="events/:slug/register" element={<EventRegistration/>}/><Route path="events/schedule-response" element={<EventScheduleResponse/>}/><Route path="marketing/consent" element={<MarketingConsentPage mode="confirm"/>}/><Route path="marketing/unsubscribe" element={<MarketingConsentPage mode="unsubscribe"/>}/><Route path="appointments/request" element={<AppointmentRequestPage/>}/><Route path="blog" element={<BlogLibrary/>}/><Route path="blog/category/:slug" element={<BlogCategoryPage/>}/><Route path="blog/:slug" element={<PublicDetailV2 kind="blog_posts"/>}/>
 <Route path="partners" element={<Navigate to="/partner-centres" replace/>}/><Route path="partner-centres" element={<PartnerCentresPage/>}/><Route path="services" element={<ServicesLandingPage/>}/><Route path="services/:serviceSlug" element={<ServiceDetailPage/>}/><Route path="support" element={<SupportPublic/>}/><Route path="company" element={<AboutPage/>}/><Route path="our-evolution" element={<RebrandPage/>}/><Route path="rebrand" element={<LegacyRebrandRedirect/>}/><Route path="contact" element={<ContactLandingPage/>}/><Route path="privacy-policy" element={<LegalPage/>}/><Route path="terms-and-conditions" element={<LegalPage/>}/><Route path="refund-returns" element={<LegalPage/>}/><Route path="rights-reserved" element={<LegalPage/>}/><Route path="pages/:slug" element={<PublicDetailV2 kind="pages"/>}/><Route path="search" element={<SearchV2/>}/><Route path="cart" element={<CartPage/>}/><Route path="*" element={<NotFound/>}/>
 </>;
export default function AppRouter(){return <BrowserRouter><AppProvider><CartProvider><Routes>
 <Route path="/" element={<PublicLayoutV2/>}>{publicRoutes()}</Route><Route path="/el" element={<PublicLayoutV2/>}>{publicRoutes()}</Route>
 <Route path="/customer-invitation" element={<CustomerInvitationPage/>}/><Route path="/login" element={<AuthPage key="login"/>}/><Route path="/register" element={<AuthPage mode="register" key="register"/>}/><Route path="/setup" element={<AuthPage mode="setup" key="setup"/>}/><Route path="/verify-email" element={<EmailAccountPage mode="verify"/>}/><Route path="/password-reset" element={<EmailAccountPage mode="reset"/>}/><Route path="/quote-response" element={<QuoteResponsePage/>}/><Route path="/payment/success" element={<PaymentResult/>}/>
 <Route path="/workspace/ai/*" element={<AiLegacyRedirect/>}/>
 <Route path="/workspace/shop/:section?" element={<WorkspaceLayout/>}><Route index element={<ShopWorkspace/>}/></Route>
 <Route path="/workspace/sales" element={<WorkspaceLayout/>}><Route index element={<SalesWorkspace/>}/><Route path="quotes" element={<SalesQuotes/>}/><Route path="orders" element={<SalesOrders/>}/><Route path="social" element={<Navigate to="/workspace/marketing/social" replace/>}/><Route path="partners" element={<SalesPartners/>}/></Route>
 <Route path="/workspace/pos" element={<Navigate to="/workspace/settings?tab=integrations&integration=pos" replace/>}/>
 <Route path={AI_ADMIN_ROOT} element={<WorkspaceLayout/>}><Route index element={<AiAssistant/>}/><Route path="readiness" element={<AiReadiness/>}/><Route path="knowledge" element={<Navigate to="/workspace/knowledge" replace/>}/><Route path="providers" element={<Navigate to={AI_PROVIDER_SETTINGS} replace/>}/><Route path="settings" element={<Navigate to={AI_PROVIDER_SETTINGS} replace/>}/><Route path="connectors" element={<AiConnectors/>}/></Route>
 <Route path="/portal/assistant" element={<WorkspaceLayout/>}><Route index element={<AiAssistant/>}/><Route path="readiness" element={<AiReadiness/>}/></Route>
 <Route path="/workspace" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="profile" element={<Profile/>}/><Route path="customers" element={<Customers/>}/><Route path="notifications" element={<NotificationDetail/>}/><Route path="registrations" element={<RegistrationReview/>}/><Route path="registrations/:id" element={<RegistrationReview/>}/><Route path="crm/leads" element={<CrmLeads/>}/><Route path="customers/:id" element={<CustomerDetail/>}/><Route path="support" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="appointments" element={<Appointments/>}/><Route path="remote" element={<RemoteRequests/>}/><Route path="files" element={<FileServices/>}/><Route path="files/services" element={<FileServices/>}/><Route path="files/read-methods" element={<FileServices/>}/><Route path="files/winols" element={<FileServices/>}/><Route path="files/vehicles" element={<FileServices/>}/><Route path="files/:id" element={<UnifiedFileOrderDetail/>}/><Route path="tuning" element={<Navigate to="/workspace/files" replace/>}/><Route path="tuning/:id" element={<LegacyTuningOrderRedirect/>}/><Route path="accounting" element={<FinancialWorkspace/>}/><Route path="payments" element={<PaymentsAdmin/>}/><Route path="messages" element={<Messages/>}/><Route path="cms" element={<CmsV2/>}/><Route path="marketing" element={<Marketing/>}/><Route path="marketing/social" element={<SocialCommerce/>}/><Route path="knowledge" element={<AiKnowledge/>}/><Route path="reports" element={<Reports/>}/><Route path="dealer-access" element={<Navigate to="/workspace/settings?tab=dealer_access" replace/>}/><Route path="settings" element={<Settings/>}/></Route>
 <Route path="/portal" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="partner" element={<PartnerPortal/>}/><Route path="vehicles" element={<PortalRecords kind="vehicles"/>}/><Route path="tools" element={<PortalRecords kind="tools"/>}/><Route path="devices" element={<PortalRecords kind="devices"/>}/><Route path="support" element={<Support/>}/><Route path="support/new" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="remote" element={<RemoteRequests/>}/><Route path="files" element={<FileServices/>}/><Route path="files/services" element={<FileServices/>}/><Route path="files/:id" element={<UnifiedFileOrderDetail/>}/><Route path="shop/orders" element={<ShopCustomerOrders/>}/><Route path="shop/favorites" element={<ShopFavorites/>}/><Route path="business" element={<BusinessAccount/>}/><Route path="business/pending" element={<BusinessAccount/>}/><Route path="wallet" element={<WalletPage/>}/><Route path="invoices" element={<Accounting portal/>}/><Route path="messages" element={<Messages/>}/><Route path="knowledge" element={<AiKnowledge/>}/><Route path="profile" element={<Profile/>}/></Route>
 </Routes><Toaster position="bottom-right" richColors/></CartProvider></AppProvider></BrowserRouter>;}
