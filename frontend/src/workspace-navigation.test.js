import {buildWorkspaceNavigation} from './workspace-navigation';

test('reports and sales quotes and orders appear as Accounting children',()=>{
 const configured=[
  {id:'accounting',label_key:'accounting',path:'/workspace/accounting',permission:'finance.read'},
  {id:'reports',label_key:'reports',path:'/workspace/reports',permission:'report.read'},
  {id:'sales_quotes',label_key:'sales_quotes',path:'/workspace/sales/quotes',permission:'sales.quotes.view'},
  {id:'sales_orders',label_key:'sales_orders',path:'/workspace/sales/orders',permission:'sales.quotes.view'},
 ];
 const nav=buildWorkspaceNavigation(configured,['finance.read','report.read','sales.quotes.view']);
 expect(nav.items.map(item=>item.id)).toEqual(['accounting']);
 expect(nav.accountingChildren.map(item=>item.id)).toEqual(['reports','sales_quotes','sales_orders']);
});

test('the Sales workspace moves under Accounting even when saved as a root menu item',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'accounting',label_key:'accounting',path:'/workspace/accounting',permission:'finance.read'},
  {id:'sales',label_key:'sales_management',path:'/workspace/sales',permission:'sales.opportunities.view'},
 ],['finance.read','sales.opportunities.view']);
 expect(nav.items.map(item=>item.id)).toEqual(['accounting','crm_leads']);
 expect(nav.accountingChildren.map(item=>item.id)).toContain('sales');
 expect(nav.accountingChildren.find(item=>item.id==='sales').path).toBe('/workspace/sales');
 expect(nav.items.map(item=>item.id)).not.toContain('sales');
});

test('Social Commerce appears as a child of Marketing, not as a flat workspace item',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'marketing',label_key:'marketing',path:'/workspace/marketing',permission:'marketing.write'},
  {id:'social_commerce',label_key:'social_commerce',path:'/workspace/sales/social',permission:'sales.social.view'},
 ],['marketing.write','sales.social.view']);
 expect(nav.items.map(item=>item.id)).toEqual(['marketing']);
 expect(nav.marketingChildren.map(item=>item.id)).toEqual(['social_commerce']);
 expect(nav.marketingChildren[0].path).toBe('/workspace/marketing/social');
});

test('Social Commerce remains reachable when staff cannot open campaign administration',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'marketing',label_key:'marketing',path:'/workspace/marketing',permission:'marketing.write'},
 ],['sales.social.view']);
 expect(nav.items.find(item=>item.id==='marketing').canNavigate).toBe(false);
 expect(nav.marketingChildren.map(item=>item.path)).toEqual(['/workspace/marketing/social']);
 expect(nav.accountingChildren).toEqual([]);
});

test('POS and Dealer access do not remain flat Administration menu items',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'accounting',label_key:'accounting',path:'/workspace/accounting',permission:'finance.read'},
  {id:'pos',label_key:'pos',path:'/workspace/pos',permission:'pos.read'},
  {id:'dealer_access',label_key:'dealer_access',path:'/workspace/dealer-access',permission:'dealer.relationships.manage'},
 ],['finance.read','pos.read','dealer.relationships.manage']);
 expect(nav.items.map(item=>item.id)).toEqual(['accounting']);
});

test('child links remain permission filtered',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'accounting',label_key:'accounting',path:'/workspace/accounting',permission:'finance.read'},
 ],['finance.read','sales.quotes.view']);
 expect(nav.accountingChildren.map(item=>item.id)).toEqual(['sales_quotes','sales_orders']);
});

test('payment providers are removed from Accounting navigation and managed in Administration',()=>{
 const nav=buildWorkspaceNavigation([
  {id:'accounting',path:'/workspace/accounting',permission:'finance.read'},
  {id:'payments',path:'/workspace/payments',permission:'payments.events.view'},
  {id:'sales_partners',path:'/workspace/sales/partners',permission:'sales.partners.view'},
 ],['finance.read','payments.events.view','sales.partners.view']);
 expect(nav.items.map(item=>item.id)).toEqual(['accounting']);
 expect(nav.accountingChildren.map(item=>item.id)).toEqual(['sales_partners']);
 expect(nav.accountingChildren.map(item=>item.id)).not.toContain('payments');
});

test('CRM Leads is a standalone workspace item, never an Accounting child',()=>{
 const configured=[
  {id:'accounting',label_key:'accounting',path:'/workspace/accounting',permission:'finance.read'},
  {id:'crm_leads',label_key:'crm_leads',path:'/workspace/crm/leads',permission:'sales.opportunities.view'},
 ];
 const nav=buildWorkspaceNavigation(configured,['finance.read','sales.opportunities.view']);
 expect(nav.items.map(item=>item.id)).toEqual(['accounting','crm_leads']);
 expect(nav.accountingChildren.map(item=>item.id)).not.toContain('crm_leads');
 expect(nav.items.find(item=>item.id==='crm_leads').path).toBe('/workspace/crm/leads');
});

test('sales staff can open CRM even without any accounting permission',()=>{
 const nav=buildWorkspaceNavigation([{id:'accounting',permission:'finance.read'}],['sales.opportunities.view']);
 expect(nav.items.some(item=>item.id==='crm_leads')).toBe(true);
 expect(nav.items.some(item=>item.id==='accounting')).toBe(true); // Sales links remain under non-clickable accounting navigation.
 expect(nav.items.find(item=>item.id==='accounting').canNavigate).toBe(false);
 expect(nav.items.find(item=>item.id==='crm_leads').canNavigate).toBeUndefined();
});

test('CRM navigation respects permission and explicit visibility',()=>{
 const source=[{id:'crm_leads',path:'/workspace/crm/leads',permission:'sales.opportunities.view'}];
 expect(buildWorkspaceNavigation(source,[]).items.some(item=>item.id==='crm_leads')).toBe(false);
 expect(buildWorkspaceNavigation([{...source[0],visible:false}],['sales.opportunities.view']).items.some(item=>item.id==='crm_leads')).toBe(false);
});
