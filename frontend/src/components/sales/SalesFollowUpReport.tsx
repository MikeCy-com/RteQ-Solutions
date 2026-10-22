import React,{useState} from 'react';
import {api} from '../../api';
import {useResourceEffect} from '../../hooks';
import {useApp} from '../../context';

export default function SalesFollowUpReport({canView,refreshKey}:{canView:boolean;refreshKey:number}) {
  const {language,error}=useApp();
  const [month,setMonth]=useState(()=>{
    const date=new Date();
    return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}`;
  });
  const [data,setData]=useState<any>(null);
  const [loadFailed,setLoadFailed]=useState(false);
  const t=(en:string,el:string)=>language==='el'?el:en;
  useResourceEffect(()=>{
    if(canView){setData(null);setLoadFailed(false);api(`/sales/reports/follow-up?month=${month}`).then(setData).catch(e=>{setLoadFailed(true);error(e);});}
  },[canView,month,refreshKey]);
  if(!canView)return null;

  const metrics=[
    ['open_tasks',t('Open now','Ανοιχτές τώρα')],
    ['overdue_open_tasks',t('Overdue','Εκπρόθεσμες')],
    ['due_in_next_7_days',t('Due in 7 days','Λήγουν σε 7 ημέρες')],
    ['created_in_month',t('Created this month','Δημιουργήθηκαν αυτόν τον μήνα')],
    ['completed_in_month',t('Completed this month','Ολοκληρώθηκαν αυτόν τον μήνα')],
  ];

  return <section className="sales-followup-report" data-testid="sales-followup-report">
    <div className="c360-section-top"><div>
      <h2>{t('Sales follow-up report','Αναφορά παρακολούθησης πωλήσεων')}</h2>
      <p>{t('Current workload is shown as of today. Monthly creation and completion counts use the selected UTC month and each task’s current owner. Reopened tasks are not counted as completed.','Ο τρέχων φόρτος εμφανίζεται όπως είναι σήμερα. Οι μηνιαίες δημιουργίες και ολοκληρώσεις αφορούν τον επιλεγμένο μήνα UTC και τον τρέχοντα υπεύθυνο της εργασίας. Οι εργασίες που άνοιξαν ξανά δεν μετρούν ως ολοκληρωμένες.')}</p>
    </div><label>{t('Activity month','Μήνας δραστηριότητας')}<input type="month" value={month} onChange={e=>setMonth(e.target.value)} data-testid="sales-followup-month"/></label></div>
    {!data?<p className="sales-actuals-empty">{loadFailed?t('The follow-up report could not be loaded.','Δεν ήταν δυνατή η φόρτωση της αναφοράς.'):t('Loading follow-up report…','Φόρτωση αναφοράς…')}</p>:<div className="sales-followup-table-wrap"><table className="sales-followup-table">
      <thead><tr><th>{t('Salesperson','Πωλητής')}</th>{metrics.map(([key,label])=><th key={key}>{label}</th>)}</tr></thead>
      <tbody>
        <tr className="sales-followup-total"><th>{t('Team total','Σύνολο ομάδας')}</th>{metrics.map(([key])=><td key={key}>{data.totals?.[key]||0}</td>)}</tr>
        {(data.owners||[]).map((owner:any)=><tr key={owner.owner_user_id||'unassigned'} data-testid={`sales-followup-owner-${owner.owner_user_id||'unassigned'}`}>
          <th>{owner.owner_name||owner.owner_user_id||t('Unassigned','Χωρίς υπεύθυνο')}</th>{metrics.map(([key])=><td key={key}>{owner[key]||0}</td>)}
        </tr>)}
      </tbody>
    </table>{!data.owners?.length&&<p className="sales-actuals-empty">{t('No follow-up tasks recorded yet.','Δεν υπάρχουν ακόμη εργασίες παρακολούθησης.')}</p>}</div>}
  </section>;
}
