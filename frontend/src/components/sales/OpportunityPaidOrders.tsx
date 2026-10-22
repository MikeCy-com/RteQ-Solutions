import React,{useState} from 'react';
import {toast} from 'sonner';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {Button,DateText} from '../Elements';
import {money} from '../customer360/FinancePanel';

export default function OpportunityPaidOrders({opportunity,language,canManage,refreshKey,onChanged,error}:{
  opportunity:any; language:string; canManage:boolean; refreshKey:number; onChanged:()=>void; error:(value:any)=>void;
}) {
  const [rows,setRows]=useState<any[]>([]),[busyId,setBusyId]=useState('');
  const t=(en:string,el:string)=>language==='el'?el:en;
  const load=()=>api(`/sales/opportunities/${opportunity.id}/orders`).then(setRows).catch(error);
  useResourceEffect(()=>{
    if(canManage&&opportunity?.stage==='won'&&opportunity?.customer_id)load();
    else setRows([]);
  },[canManage,opportunity?.id,opportunity?.stage,opportunity?.customer_id,refreshKey]);
  if(!canManage||opportunity?.stage!=='won'||!opportunity?.customer_id)return null;

  const attribute=async(row:any)=>{
    setBusyId(row.id);
    const current=row.attribution_opportunity_id===opportunity.id;
    try{
      await api(`/sales/orders/${encodeURIComponent(row.id)}/attribution`,'PUT',{
        opportunity_id:current?null:opportunity.id,revision:row.attribution_revision||0,
      });
      toast.success(current?t('Order credit removed.','Αφαιρέθηκε η απόδοση παραγγελίας.'):t('Order attributed to salesperson.','Η παραγγελία αποδόθηκε στον πωλητή.'));
      onChanged();
    }catch(e){error(e);}finally{setBusyId('');}
  };

  return <section className="sales-order-attribution" data-testid="sales-order-attribution">
    <div className="sales-order-attribution-heading"><div><h3>{t('Paid Shop orders','Πληρωμένες παραγγελίες καταστήματος')}</h3><p>{t('Select an order to credit this Won opportunity’s owner. Only verified payments count, and refunds reduce the credited amount.','Επιλέξτε παραγγελία για να πιστωθεί στον υπεύθυνο αυτής της κερδισμένης ευκαιρίας. Μετρούν μόνο επαληθευμένες πληρωμές και οι επιστροφές μειώνουν το ποσό.')}</p></div></div>
    {rows.length?rows.map(row=>{
      const attributed=row.attribution_opportunity_id===opportunity.id;
      const other=!!row.attribution_opportunity_id&&!attributed;
      const orderNo=row.order_no||row.id.slice(0,8);
      return <article className="sales-order-attribution-row" key={row.id} data-testid={`sales-attribution-order-${row.id}`}>
        <div><strong>{orderNo}</strong><small><DateText value={row.verified_at||row.created_at}/> · {row.payment_status}</small></div>
        <div><strong>{money(row.net_collected_minor,row.currency||'EUR',language)}</strong><small>{t('Net after refunds','Καθαρό μετά τις επιστροφές')}</small></div>
        <Button variant="secondary small" disabled={busyId===row.id||row.net_collected_minor<=0&&!attributed} data-testid={`sales-attribute-order-${row.id}`} onClick={()=>attribute(row)}>
          {busyId===row.id?t('Saving…','Αποθήκευση…'):attributed?t('Remove credit','Αφαίρεση απόδοσης'):other?t('Move credit here','Μεταφορά απόδοσης εδώ'):row.net_collected_minor<=0?t('Fully refunded','Πλήρης επιστροφή'):t('Attribute to this owner','Απόδοση σε αυτόν τον υπεύθυνο')}
        </Button>
      </article>;
    }):<p className="sales-actuals-empty">{t('No provider-verified paid Shop orders for this customer.','Δεν υπάρχουν επαληθευμένες πληρωμένες παραγγελίες καταστήματος για αυτόν τον πελάτη.')}</p>}
  </section>;
}
