import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,download} from '../../api';
import SalesPartnerPerformance from './SalesPartnerPerformance';

jest.mock('../../api',()=>({api:jest.fn(),download:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../customer360/FinancePanel',()=>({money:(amount,currency)=>`${currency} ${(amount/100).toFixed(2)}`}));
jest.mock('../Elements',()=>({Button:({children,...props})=>require('react').createElement('button',props,children),HelpHint:require('../HelpHint').default}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockResolvedValue({page:1,page_size:20,total:1,items:[{
  dealer_org_id:'partner-1',dealer_name:'Eastern Workshop',currency:'EUR',verified_order_count:2,
  gross_merchandise_minor:12500,provider_refunded_minor:500,net_collected_minor:14000,units_sold:3,
 }]});
 download.mockResolvedValue(undefined);
});

test('shows partner collections by currency and exports the verified payment month',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesPartnerPerformance canView refreshKey={0}/>);await flush();await flush();});

 const help=container.querySelector('button[aria-label="More information: Dealer revenue"]');
 expect(help).not.toBeNull();
 await act(async()=>help.click());
 expect(document.body.querySelector('[data-testid="help-hint-popover"]').textContent).toContain('not a dealer payout');
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})));
 expect(document.body.querySelector('[data-testid="help-hint-popover"]')).toBeNull();
 const month=container.querySelector('[data-testid="sales-partner-report-month"]').value;
 expect(api).toHaveBeenCalledWith(`/sales/reports/partners?month=${month}&page=1&page_size=20`);
 const row=container.querySelector('[data-testid="sales-partner-row-partner-1-EUR"]');
 expect(row.textContent).toContain('Eastern Workshop');
 expect(row.textContent).toContain('2');
 expect(row.textContent).toContain('EUR 125.00');
 expect(row.textContent).toContain('EUR 5.00');
 expect(row.textContent).toContain('EUR 140.00');
 expect(row.textContent).toContain('3');

 await act(async()=>{container.querySelector('[data-testid="sales-partner-report-export"]').click();await flush();});
 expect(download).toHaveBeenCalledWith(`/sales/reports/partners.csv?month=${month}`,`rteq-sales-partners-${month}.csv`);
 await act(async()=>{root.unmount();});container.remove();
});
