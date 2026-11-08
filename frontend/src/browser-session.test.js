import {api} from './api';
import {browserSessionTransportAvailable,confirmBrowserSession} from './browser-session';
jest.mock('./api',()=>({...jest.requireActual('./api'),api:jest.fn()}));

test.each([
 ['https://app.example.test/login','https://app.example.test/api/v1',true],
 ['https://app.example.test/login','/api/v1',true],
 ['https://www.app.example.test/portal','/api/v1',true],
 ['http://rteqsolutions.com/login','/api/v1',false],
 ['http://187.126.13.247/portal','/api/v1',false],
 ['https://app.example.test/login','http://app.example.test/api/v1',false],
 ['http://187.126.13.247/login','http://187.126.13.247/api/v1',false],
 ['https://app.example.test/login','http://187.126.13.247/api/v1',false],
 ['http://app.example.test/login','https://app.example.test/api/v1',false],
 ['http://localhost:3000/login','http://127.0.0.1:8000/api/v1',true],
 ['http://[::1]:3000/login','http://[::1]:8000/api/v1',true],
 ['http://localhost.evil.test/login','http://localhost.evil.test/api/v1',false],
 ['http://localhost:3000/login','http://187.126.13.247/api/v1',false],
 ['not a URL','https://app.example.test/api/v1',false],
])('cookie sessions on %s with %s are available: %s',(page,backend,expected)=>{
 expect(browserSessionTransportAvailable(page,backend)).toBe(expected);
});

test('sign-in requires a fresh persisted session and uses its current user and CSRF',async()=>{
 const session={user:{id:'user-1',roles:['admin']},csrf:'fresh-proof'};
 api.mockResolvedValueOnce(session);
 await expect(confirmBrowserSession('user-1')).resolves.toBe(session);
 expect(api).toHaveBeenCalledWith('/auth/session');
});

test.each([{user:null,csrf:''},{user:{id:'other'},csrf:'proof'},{user:{id:'user-1'},csrf:''},
 {user:{id:'user-1'},csrf:null}])('does not accept a login response without a persisted matching session',async response=>{
 api.mockResolvedValueOnce(response);
 await expect(confirmBrowserSession('user-1')).rejects.toMatchObject({code:'SESSION_NOT_PERSISTED'});
});
