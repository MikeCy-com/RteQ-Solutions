import React from 'react';
import {BrowserRouter,Routes,Route,Navigate} from 'react-router-dom';
import {Toaster} from './components/ui/sonner';
import {AppProvider} from './context';
import {PublicLayout,WorkspaceLayout} from './components/Layouts';
import HomePage,{ServicesPage,CompanyPage,ContactPage,ShopPage,ContentPage} from './pages/PublicPages';
import AuthPage from './pages/AuthPage';
import Dashboard from './pages/Dashboard';
import Customers,{CustomerDetail,PortalRecords} from './pages/Customers';
import Support,{TicketDetail} from './pages/Support';
import Cms from './pages/Cms';
import FileServices,{FileOrderDetail} from './pages/FileServices';
import WalletPage,{Accounting} from './pages/Finance';
import Messages from './pages/Messages';
import {Knowledge,Marketing,Reports,Settings,Profile} from './pages/Management';
import './App.css';
export default function AppRouter(){return <BrowserRouter><AppProvider><Routes><Route element={<PublicLayout/>}><Route path="/" element={<HomePage/>}/><Route path="/services" element={<ServicesPage/>}/><Route path="/shop" element={<ShopPage/>}/><Route path="/company" element={<CompanyPage/>}/><Route path="/contact" element={<ContactPage/>}/><Route path="/pages/:slug" element={<ContentPage/>}/></Route><Route path="/login" element={<AuthPage key="login"/>}/><Route path="/register" element={<AuthPage mode="register" key="register"/>}/><Route path="/setup" element={<AuthPage mode="setup" key="setup"/>}/><Route path="/workspace" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="customers" element={<Customers/>}/><Route path="customers/:id" element={<CustomerDetail/>}/><Route path="support" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="files" element={<FileServices/>}/><Route path="files/:id" element={<FileOrderDetail/>}/><Route path="accounting" element={<Accounting/>}/><Route path="messages" element={<Messages/>}/><Route path="cms" element={<Cms/>}/><Route path="marketing" element={<Marketing/>}/><Route path="knowledge" element={<Knowledge/>}/><Route path="reports" element={<Reports/>}/><Route path="settings" element={<Settings/>}/></Route><Route path="/portal" element={<WorkspaceLayout/>}><Route index element={<Dashboard/>}/><Route path="vehicles" element={<PortalRecords kind="vehicles"/>}/><Route path="tools" element={<PortalRecords kind="tools"/>}/><Route path="support" element={<Support/>}/><Route path="support/:id" element={<TicketDetail/>}/><Route path="files" element={<FileServices/>}/><Route path="files/:id" element={<FileOrderDetail/>}/><Route path="wallet" element={<WalletPage/>}/><Route path="invoices" element={<Accounting portal/>}/><Route path="messages" element={<Messages/>}/><Route path="knowledge" element={<Knowledge/>}/><Route path="profile" element={<Profile/>}/></Route><Route path="*" element={<Navigate to="/" replace/>}/></Routes><Toaster position="bottom-right" richColors/></AppProvider></BrowserRouter>;}