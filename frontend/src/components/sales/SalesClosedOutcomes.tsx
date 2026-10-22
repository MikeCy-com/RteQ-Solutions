import React,{useState} from 'react';
import {CalendarDays,TrendingUp} from 'lucide-react';
import {api} from '../../api';
import {useApp} from '../../context';
import {useResourceEffect} from '../../hooks';
import {money} from '../customer360/FinancePanel';
import {Notice} from '../Elements';
import './SalesClosedOutcomes.css';

const localMonth=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;};

export default function SalesClosedOutcomes({owners=[],canAssign=false}:{owners?:any[];canAssign?:boolean}){
 const{language,error}=useApp();
 const[month,setMonth]=useState(localMonth),[owner,setOwner]=useState(''),[data,setData]=useState<any>(null);
 const t=(en:string,el:string)=>language==='el'?el:en;
 useResourceEffect(()=>{const query=new URLSearchParams({month});if(owner)query.set('owner_user_id',owner);api(`/sales/reports/closed-outcomes?${query.toString()}`).then(setData).catch(error);},[month,owner]);
 if(!data)return <div className="sales-closed-outcomes-loading" aria-busy="true">{t('Loading close history…','Φόρτωση ιστορικού κλεισιμάτων…')}</div>;
 const currencies=[...new Set([...Object.keys(data.outcomes?.won?.estimated_values_by_currency||{}),...Object.keys(data.outcomes?.lost?.estimated_values_by_currency||{})])].sort();
 return <section className="sales-closed-outcomes" data-testid="sales-closed-outcomes"><header><div><span className="eyebrow">{t('Sales history','Ιστορικό πωλήσεων')}</span><h2><TrendingUp size={18}/>{t('Closed opportunity outcomes','Αποτελέσματα κλεισμένων ευκαιριών')}</h2><p>{t('Win rate by close month. Amounts are pipeline estimates, not actual orders or collected revenue.','Ποσοστό επιτυχίας ανά μήνα κλεισίματος. Τα ποσά είναι εκτιμήσεις pipeline, όχι παραγγελίες ή εισπραχθέντα έσοδα.')}</p></div><div className="sales-closed-outcomes-filters"><label><span>{t('Close month','Μήνας κλεισίματος')}</span><span className="sales-closed-month-input"><CalendarDays size={14}/><input type="month" value={month} onChange={e=>e.target.value&&setMonth(e.target.value)} data-testid="sales-closed-month"/></span></label>{canAssign&&<label><span>{t('Sales representative','Πωλητής')}</span><select value={owner} onChange={e=>setOwner(e.target.value)} data-testid="sales-closed-owner"><option value="">{t('All representatives','Όλοι οι πωλητές')}</option>{owners.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></label>}</div></header>
  <div className="sales-closed-outcomes-metrics"><article><span>{t('Win rate','Ποσοστό επιτυχίας')}</span><strong data-testid="sales-period-win-rate">{data.win_rate_percentage==null?'—':`${Number(data.win_rate_percentage).toFixed(1)}%`}</strong><small>{data.won_opportunity_count} {t('won of','κερδισμένες από')} {data.closed_opportunity_count}</small></article><article><span>{t('Won opportunities','Κερδισμένες ευκαιρίες')}</span><strong>{data.won_opportunity_count}</strong></article><article><span>{t('Lost opportunities','Χαμένες ευκαιρίες')}</span><strong>{data.lost_opportunity_count}</strong></article></div>
  {currencies.length>0?<div className="sales-closed-outcomes-values">{currencies.map(currency=><article key={currency}><strong>{currency}</strong><div><span>{t('Won estimate','Εκτίμηση κερδισμένων')}</span><b>{money(data.outcomes.won.estimated_values_by_currency[currency]||0,currency,language)}</b></div><div><span>{t('Lost estimate','Εκτίμηση χαμένων')}</span><b>{money(data.outcomes.lost.estimated_values_by_currency[currency]||0,currency,language)}</b></div></article>)}</div>:<p className="sales-closed-outcomes-empty">{t('No opportunities have a reliable close date in this month.','Δεν υπάρχουν ευκαιρίες με αξιόπιστη ημερομηνία κλεισίματος για αυτόν τον μήνα.')}</p>}
  {data.missing_close_date_count>0&&<Notice>{t(`${data.missing_close_date_count} older closed opportunities have no reliable close timestamp and are excluded from monthly results.`,`${data.missing_close_date_count} παλαιότερες κλεισμένες ευκαιρίες δεν έχουν αξιόπιστη χρονική σήμανση και εξαιρούνται από τα μηνιαία αποτελέσματα.`)}</Notice>}
 </section>;
}
