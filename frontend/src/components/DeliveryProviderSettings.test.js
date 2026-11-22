import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api} from '../api';
import DeliveryProviderSettings from './DeliveryProviderSettings';

let mockLanguage='en';
let mockUser={roles:['admin'],permissions:['settings.write']};
jest.mock('../api',()=>({api:jest.fn()}));
jest.mock('../context',()=>({useApp:()=>({
 language:mockLanguage,user:mockUser,error:jest.fn()
})}));
jest.mock('../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('./Elements',()=>({
 Button:({children,variant,...props})=><button {...props}>{children}</button>,
 Field:({label,children})=><label>{label}{children}</label>,
 Notice:({children})=><div>{children}</div>,
 Badge:({value})=><span>{value}</span>
}));
globalThis.IS_REACT_ACT_ENVIRONMENT=true;

let root,container;
const settings={
 smtp:{revision:1,validated:false,host:'',sender:'',username:'',port:587,
       security:'starttls',password_configured:false},
 twilio:{revision:1,validated:true,account_sid:'AC123',token_configured:true,
         sender_number:'+35799000000',messaging_service_sid:'',
         sms_send_enabled:false,
         sms_release_gates:{verified_phone_ownership:false,verified_sms_consent:false,
           stop_start_webhook_tested:false,sandbox_delivery_tested:false}},
 event_email:{revision:1,enabled:false,effective_enabled:false,environment_override:'0'}
};
beforeEach(()=>{api.mockReset();api.mockResolvedValue(settings);
 mockLanguage='en';mockUser={roles:['admin'],permissions:['settings.write']};
 container=document.createElement('div');root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());});

test('validated Twilio account never appears as an activated SMS sender',async()=>{
 await act(async()=>root.render(<DeliveryProviderSettings/>));
 const status=container.querySelector('[data-testid="sms-compliance-status"]');
 expect(status).not.toBeNull();
 expect(status.textContent).toContain('SMS sending: DISABLED');
 expect(status.querySelectorAll('li')).toHaveLength(4);
 expect(status.textContent).toContain('Verified SMS-specific consent: Pending');
 expect(status.textContent).toContain('STOP / START webhook testing: Pending');
 expect(status.textContent).toContain('SMS sandbox delivery testing: Pending');
});

test('SMS compliance status is localized into Greek',async()=>{
 mockLanguage='el';
 await act(async()=>root.render(<DeliveryProviderSettings/>));
 const status=container.querySelector('[data-testid="sms-compliance-status"]');
 expect(status.textContent).toContain('Αποστολή SMS: ΑΠΕΝΕΡΓΟΠΟΙΗΜΕΝΗ');
 expect(status.textContent).toContain('Εκκρεμεί');
});

test('provider settings remain inaccessible without administrator role',async()=>{
 mockUser={roles:['marketing_manager'],permissions:['settings.write']};
 await act(async()=>root.render(<DeliveryProviderSettings/>));
 expect(container.querySelector('[data-testid="sms-compliance-status"]')).toBeNull();
 expect(api).not.toHaveBeenCalled();
});
