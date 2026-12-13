import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,publicApi} from '../api';
import * as session from '../browser-session';
import AuthPage from './AuthPage';
import EmailAccountPage from './EmailAccountPage';

let mockLoginSearch='';
const mockSignIn=jest.fn(),mockError=jest.fn(),mockNavigate=jest.fn();
jest.mock('../api',()=>({...jest.requireActual('../api'),api:jest.fn(),publicApi:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({language:'en',t:key=>key,error:mockError,signIn:mockSignIn,
 config:{brand:{name:'RTEQ',logo:'/brand/logo.svg'},content:{en:{}}}})}));
jest.mock('react-router-dom',()=>({useNavigate:()=>mockNavigate,useSearchParams:()=>[new URLSearchParams(mockLoginSearch)],
 Link:({children,to,...props})=><a href={to} {...props}>{children}</a>}));
jest.mock('../components/Layouts',()=>({LanguageSwitch:()=>null}));
jest.mock('../components/Elements',()=>({Field:({children})=><label>{children}</label>,
 Button:({children,...props})=><button {...props}>{children}</button>}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
let root,container,available;
beforeEach(()=>{
 mockLoginSearch='';jest.clearAllMocks();api.mockReset();publicApi.mockReset();
 available=jest.spyOn(session,'secureBrowserSessionAvailable').mockReturnValue(true);
 container=document.createElement('div');root=createRoot(container);
});
afterEach(async()=>{await act(async()=>root.unmount());available.mockRestore();});
const submit=()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));

test.each(['login','register','setup'])('HTTP %s page shows HTTPS instructions without credential fields',async mode=>{
 available.mockReturnValue(false);
 await act(async()=>root.render(<AuthPage mode={mode}/>));
 expect(container.querySelector('[data-testid="secure-access-required"]')).not.toBeNull();
 expect(container.querySelector('input')).toBeNull();
 expect(container.querySelector('form')).toBeNull();
 expect(api).not.toHaveBeenCalled();
});

test.each(['verify','reset'])('HTTP %s account page does not submit credentials or tokens',async mode=>{
 available.mockReturnValue(false);
 await act(async()=>root.render(<EmailAccountPage mode={mode}/>));
 expect(container.querySelector('[data-testid="secure-access-required"]')).not.toBeNull();
 expect(container.querySelector('form')).toBeNull();
 expect(publicApi).not.toHaveBeenCalled();
});

test('MFA completion waits for the persisted cookie session before opening admin',async()=>{
 let resolveSession;
 const fresh={user:{id:'admin-1',roles:['admin']},csrf:'fresh-csrf'};
 api.mockResolvedValueOnce({mfa_required:true,challenge:'challenge-1'})
  .mockResolvedValueOnce({user:{id:'admin-1',roles:['admin']},csrf:'login-csrf'})
  .mockImplementationOnce(()=>new Promise(resolve=>{resolveSession=resolve;}));
 await act(async()=>root.render(<AuthPage/>));
 await act(async()=>submit());
 expect(container.querySelector('[data-testid="mfa-code"]')).not.toBeNull();
 await act(async()=>submit());
 expect(mockSignIn).not.toHaveBeenCalled();expect(mockNavigate).not.toHaveBeenCalled();
 await act(async()=>resolveSession(fresh));
 expect(mockSignIn).toHaveBeenCalledWith(fresh);
 expect(mockNavigate).toHaveBeenCalledWith('/workspace');
});

test('a missing cookie session leaves login visible with an explicit error',async()=>{
 api.mockResolvedValueOnce({user:{id:'user-1',roles:['customer']},csrf:'login-csrf'})
  .mockResolvedValueOnce({user:null,csrf:''});
 await act(async()=>root.render(<AuthPage/>));await act(async()=>submit());
 expect(mockNavigate).not.toHaveBeenCalled();expect(mockSignIn).not.toHaveBeenCalled();
 expect(mockError).toHaveBeenCalledWith(expect.objectContaining({code:'SESSION_NOT_PERSISTED'}));
 expect(container.querySelector('[data-testid="auth-form"]')).not.toBeNull();
});

test('cart login survives signup navigation and returns only to the fixed cart path',async()=>{
 mockLoginSearch='next=cart';
 const user={id:'customer',roles:['customer'],account_type:'individual'};
 api.mockResolvedValueOnce({user,csrf:'issued'}).mockResolvedValueOnce({user,csrf:'confirmed'});
 await act(async()=>root.render(<AuthPage/>));
 expect(container.querySelector('[data-testid="auth-switch-link"]').getAttribute('href')).toBe('/register?next=cart');
 await act(async()=>submit());
 expect(mockNavigate).toHaveBeenCalledWith('/cart');
});
