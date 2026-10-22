export function websiteLeadConversionDraft(enquiry,ownerUserId=''){
 return {
  title:`Website: ${enquiry.subject||''}`.slice(0,200),
  company_name:enquiry.name||'',
  owner_user_id:ownerUserId||'',
  priority:'normal',
  next_action:'Reply to website enquiry'
 };
}

export function websiteLeadConversionPayload(form){
 return {
  title:(form.title||'').trim(),
  company_name:(form.company_name||'').trim(),
  owner_user_id:form.owner_user_id||null,
  priority:form.priority||'normal',
  next_action:(form.next_action||'').trim()
 };
}
