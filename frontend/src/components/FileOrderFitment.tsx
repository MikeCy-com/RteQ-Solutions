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
 if(!rows.length&&!controlUnits.length&&!vehicleSnapshot)return null;
 const greek=language==='el';
 return <section className="file-order-fitment" data-testid="file-order-fitment">
  <h3>{greek?'Τεχνική λήψη και συμβατότητα':'Technical intake and fitment'}</h3>
  {vehicleSnapshot&&<p className="file-order-vehicle-snapshot" data-testid="file-order-vehicle-snapshot">
   {[vehicleSnapshot.make,vehicleSnapshot.model,vehicleSnapshot.year,vehicleSnapshot.engine&&`${greek?'Κινητήρας':'Engine'} ${vehicleSnapshot.engine}`,vehicleSnapshot.transmission,vehicleSnapshot.fuel_type,vehicleSnapshot.mileage_km!=null?`${vehicleSnapshot.mileage_km} km`:null,vehicleSnapshot.ecu_identifier&&`ECU ${vehicleSnapshot.ecu_identifier}`,vehicleSnapshot.tcu_identifier&&`TCU ${vehicleSnapshot.tcu_identifier}`].filter(Boolean).join(' · ')}
  </p>}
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
