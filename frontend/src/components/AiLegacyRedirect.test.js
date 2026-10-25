import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import AiLegacyRedirect from './AiLegacyRedirect';
let mockLocation;
jest.mock('react-router-dom',()=>({useLocation:()=>mockLocation,Navigate:({to})=><a href={to}>Redirect</a>}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test.each(['/workspace/ai/settings','/workspace/ai/providers'])('legacy provider link %s reaches the canonical Integration AI tab',async pathname=>{
 mockLocation={pathname,search:'?customer=c1&tab=old'};
 const container=document.createElement('div'),root=createRoot(container);
 try{
  await act(async()=>root.render(<AiLegacyRedirect/>));
  const target=new URL(container.querySelector('a').getAttribute('href'),'https://test.invalid');
  expect(target.pathname).toBe('/workspace/settings');
  expect(target.searchParams.get('tab')).toBe('integrations');
  expect(target.searchParams.get('integration')).toBe('ai');
  expect(target.searchParams.get('customer')).toBe('c1');
 }finally{await act(async()=>root.unmount());}
});
