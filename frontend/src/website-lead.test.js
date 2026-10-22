import {websiteLeadConversionDraft,websiteLeadConversionPayload} from './website-lead';

test('website enquiry starts a draft from the provided contact details without inventing CRM links',()=>{
 const draft=websiteLeadConversionDraft({subject:'Workshop software enquiry',name:'Alex Driver'},'rep-1');
 expect(draft).toEqual({title:'Website: Workshop software enquiry',company_name:'Alex Driver',owner_user_id:'rep-1',
  priority:'normal',next_action:'Reply to website enquiry'});
});

test('conversion payload sends editable lead data and leaves source/customer linking to the server',()=>{
 const payload=websiteLeadConversionPayload({title:' Website: ECU tools ',company_name:' Garage A ',owner_user_id:'rep-2',priority:'high',next_action:' Call back '});
 expect(payload).toEqual({title:'Website: ECU tools',company_name:'Garage A',owner_user_id:'rep-2',priority:'high',next_action:'Call back'});
 expect(payload).not.toHaveProperty('source');
 expect(payload).not.toHaveProperty('customer_id');
});
