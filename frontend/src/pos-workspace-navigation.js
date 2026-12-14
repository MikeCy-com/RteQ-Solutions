export function posWorkspaceSections({canSell,canManage,canRead,canReport}){
 const sections=[];
 if(canSell)sections.push('sale');
 if(canManage||canReport)sections.push('terminals');
 if(canRead||canManage)sections.push('receipts');
 if(canRead)sections.push('history');
 const defaultId=canSell?'sale':(canManage||canReport)?'terminals':canRead?'receipts':sections[0]||'sale';
 return {sections,defaultId};
}
