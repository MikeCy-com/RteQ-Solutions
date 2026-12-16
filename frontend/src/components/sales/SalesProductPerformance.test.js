import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {api,download} from '../../api';
import SalesProductPerformance from './SalesProductPerformance';

jest.mock('../../api',()=>({api:jest.fn(),download:jest.fn()}));
jest.mock('../../context',()=>({useApp:()=>({language:'en',error:jest.fn()})}));
jest.mock('../../hooks',()=>({useResourceEffect:(effect,deps)=>require('react').useEffect(effect,deps)}));
jest.mock('../customer360/FinancePanel',()=>({money:(amount,currency)=>`${currency} ${(amount/100).toFixed(2)}`}));
jest.mock('../Elements',()=>({Button:({children,...props})=>require('react').createElement('button',props,children),HelpHint:require('../HelpHint').default}));

globalThis.IS_REACT_ACT_ENVIRONMENT=true;

beforeEach(()=>{
 jest.clearAllMocks();
 api.mockResolvedValue({page:1,page_size:20,total:25,items:[{
  product_id:'product-1',title:'Brake sensor',sku:'BRK-01',brand_id:'brand-1',category_ids:['category-1'],
  currency:'EUR',verified_order_count:2,units_sold:3,gross_merchandise_minor:12500,
 }]});
 download.mockResolvedValue(undefined);
});

test('shows verified product performance and exports the selected month',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesProductPerformance canView refreshKey={0}/>);await flush();await flush();});

 const help=container.querySelector('button[aria-label="More information: Gross merchandise"]');
 expect(help).not.toBeNull();
 await act(async()=>help.click());
 expect(document.body.querySelector('[data-testid="help-hint-popover"]').textContent).toContain('immutable merchandise subtotals');
 await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})));
 expect(document.body.querySelector('[data-testid="help-hint-popover"]')).toBeNull();
 const month=container.querySelector('[data-testid="sales-product-report-month"]').value;
 expect(api).toHaveBeenCalledWith(`/sales/reports/products?month=${month}&page=1&page_size=20`);
 const row=container.querySelector('[data-testid="sales-product-row-product-1-EUR"]');
 expect(row.textContent).toContain('Brake sensor');
 expect(row.textContent).toContain('brand-1');
 expect(row.textContent).toContain('category-1');
 expect(row.textContent).toContain('3');
 expect(row.textContent).toContain('EUR 125.00');

 await act(async()=>{container.querySelector('[data-testid="sales-product-report-export"]').click();await flush();});
 expect(download).toHaveBeenCalledWith(`/sales/reports/products.csv?month=${month}`,`rteq-sales-products-${month}.csv`);
 await act(async()=>{root.unmount();});container.remove();
});

test('paginates the authorized product report',async()=>{
 const container=document.createElement('div');document.body.appendChild(container);const root=createRoot(container);
 const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
 await act(async()=>{root.render(<SalesProductPerformance canView refreshKey={0}/>);await flush();await flush();});
 const month=container.querySelector('[data-testid="sales-product-report-month"]').value;
 await act(async()=>{container.querySelector('[data-testid="sales-product-report-next"]').click();await flush();await flush();});
 expect(api).toHaveBeenLastCalledWith(`/sales/reports/products?month=${month}&page=2&page_size=20`);
 await act(async()=>{root.unmount();});container.remove();
});
