import React from 'react';
import {Outlet,useLocation} from 'react-router-dom';
import {useApp} from '../context';

export function WorkspaceOutlet(){
 const{language}=useApp(),location=useLocation();
 return <WorkspacePageBoundary key={location.pathname+location.search} language={language}><Outlet/></WorkspacePageBoundary>;
}

export class WorkspacePageBoundary extends React.Component<{children:React.ReactNode;language:string},{failed:boolean}>{
 state={failed:false};
 static getDerivedStateFromError(){return {failed:true};}
 render(){
  if(!this.state.failed)return this.props.children;
  const el=this.props.language==='el';
  return <section className="empty-state" role="alert" data-testid="workspace-page-error">
   <h1>{el?'Δεν ήταν δυνατή η εμφάνιση της σελίδας':'This page could not be displayed'}</h1>
   <p>{el?'Δοκιμάστε ξανά ή επιλέξτε άλλη σελίδα από το μενού.':'Try loading it again or choose another page from the menu.'}</p>
   <button className="btn secondary" onClick={()=>this.setState({failed:false})}>{el?'Δοκιμάστε ξανά':'Try again'}</button>
  </section>;
 }
}
