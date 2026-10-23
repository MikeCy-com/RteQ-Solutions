import React from 'react';

const labels:Record<string,[string,string]>={
 confirmed:['Verified','Επαληθευμένο'],needs_review:['Review required','Απαιτείται έλεγχος'],
 unsupported:['Not supported','Δεν υποστηρίζεται'],restricted:['Restricted','Περιορισμένο'],
};
const explanations:Record<string,[string,string]>={
 confirmed:['Catalogue compatibility is confirmed. Final pricing remains separately gated.','Η συμβατότητα έχει επιβεβαιωθεί στον κατάλογο. Η τελική τιμολόγηση παραμένει ξεχωριστά περιορισμένη.'],
 needs_review:['A reviewed fitment and lawful-service approval are required before submission.','Απαιτείται επαληθευμένη εφαρμογή και έγκριση νόμιμης υπηρεσίας πριν από την υποβολή.'],
 unsupported:['The catalogue marks this service as unsupported for the selected fitment.','Ο κατάλογος σημειώνει ότι η υπηρεσία δεν υποστηρίζεται για την επιλεγμένη εφαρμογή.'],
 restricted:['The catalogue marks this fitment as restricted. Submission is blocked.','Ο κατάλογος σημειώνει ότι αυτή η εφαρμογή είναι περιορισμένη. Η υποβολή είναι κλειστή.'],
};

export default function FileOrderFitment({items=[],language='en',controlUnits=[],vehicleSnapshot=null}:{items:any[];language:string;controlUnits?:any[];vehicleSnapshot?:any}){
 const rows=items.filter(item=>item.fitment);
 const greek=language==='el';
 const customerDetails=vehicleSnapshot?[
  [greek?'Χώρα ταξινόμησης':'Registration country',vehicleSnapshot.registration_country],
  [greek?'Τροποποιήσεις':'Modifications',vehicleSnapshot.modifications],
  [greek?'Τεχνικές σημειώσεις πελάτη':'Customer technical notes',vehicleSnapshot.technical_details],
 ].filter(([,value])=>typeof value==='string'&&value.trim()):[];
 if(!rows.length&&!controlUnits.length&&!vehicleSnapshot)return null;
 return <section className="file-order-fitment" data-testid="file-order-fitment">
  <h3>{greek?'Τεχνική λήψη και συμβατότητα':'Technical intake and fitment'}</h3>
  {vehicleSnapshot&&<p className="file-order-vehicle-snapshot" data-testid="file-order-vehicle-snapshot">
   {[vehicleSnapshot.make,vehicleSnapshot.model,vehicleSnapshot.year,vehicleSnapshot.engine&&`${greek?'Κινητήρας':'Engine'} ${vehicleSnapshot.engine}`,vehicleSnapshot.transmission,vehicleSnapshot.fuel_type,vehicleSnapshot.mileage_km!=null?`${vehicleSnapshot.mileage_km} km`:null,vehicleSnapshot.ecu_identifier&&`ECU ${vehicleSnapshot.ecu_identifier}`,vehicleSnapshot.tcu_identifier&&`TCU ${vehicleSnapshot.tcu_identifier}`].filter(Boolean).join(' · ')}
  </p>}
  {!!customerDetails.length&&<dl className="file-order-customer-details" data-testid="file-order-customer-details">
   {customerDetails.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
  </dl>}
  {!!vehicleSnapshot?.technical_control_units?.length&&<div className="file-order-customer-control-units" data-testid="file-order-customer-control-units">
   <h4>{greek?'Μονάδες που δήλωσε ο πελάτης':'Customer-reported control units'}</h4>
   {vehicleSnapshot.technical_control_units.map((unit:any,index:number)=><article key={String(unit.unit_type||'other')+'-'+index}>
    <strong>{(unit.unit_type||'other').toUpperCase()}{unit.manufacturer||unit.model?' · '+[unit.manufacturer,unit.model].filter(Boolean).join(' '):''}</strong>
    {!!unit.hardware_ids?.length&&<small>HW: {unit.hardware_ids.join(', ')}</small>}
    {!!unit.software_ids?.length&&<small>SW: {unit.software_ids.join(', ')}</small>}
    {!!unit.calibration_ids?.length&&<small>{greek?'Βαθμονόμηση: ':'Calibration: '}{unit.calibration_ids.join(', ')}</small>}
   </article>)}
  </div>}
  {!!controlUnits.length&&<div className="file-order-control-units" data-testid="file-order-control-units">{controlUnits.map(unit=><article key={unit.id} data-testid={`file-order-control-unit-${unit.id}`}>
   <strong>{`${(unit.unit_type||'control').toUpperCase()} · ${unit.manufacturer||''} ${unit.model||''}`.trim()}</strong>
   <span>{greek?'Επαλήθευση: ':'Verification: '}{unit.verification_state||'needs_review'}</span>
   {!!unit.hardware_ids?.length&&<small>HW: {unit.hardware_ids.join(', ')}</small>}
   {!!unit.software_ids?.length&&<small>SW: {unit.software_ids.join(', ')}</small>}
   {!!unit.calibration_ids?.length&&<small>{greek?'Βαθμονόμηση: ':'Calibration: '}{unit.calibration_ids.join(', ')}</small>}
  </article>)}</div>}
  {!!rows.length&&<h4>{greek?'Έλεγχος συμβατότητας υπηρεσιών':'Service fitment review'}</h4>}
  {rows.map(item=>{const state=item.fitment.state||'needs_review';return <article key={item.id} data-testid={`file-order-fitment-${item.id}`}>
   <strong>{typeof item.name==='string'?item.name:item.name?.[greek?'el':'en']||item.service_id}</strong>
   <span className={`fitment-state fitment-state-${state}`}>{labels[state]?.[greek?1:0]||state}</span>
   <p>{explanations[state]?.[greek?1:0]||explanations.needs_review[greek?1:0]}</p>
  </article>;})}
 </section>;
}
