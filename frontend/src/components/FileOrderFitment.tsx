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
const reportLabels:Record<string,[string,string]>={
 vehicle_type:['Vehicle type','Τύπος οχήματος'],make:['Make','Μάρκα'],model:['Model','Μοντέλο'],
 generation:['Generation / variant','Γενιά / έκδοση'],model_year:['Model year','Έτος μοντέλου'],
 production_year:['Production year','Έτος κατασκευής'],market:['Market','Αγορά'],body_style:['Body style','Αμάξωμα'],
 drivetrain:['Drivetrain','Κίνηση'],fuel_type:['Fuel type','Καύσιμο'],displacement_cc:['Displacement (cc)','Κυβισμός (cc)'],
 engine_code:['Engine code','Κωδικός κινητήρα'],cylinders:['Cylinders','Κύλινδροι'],power_kw:['Power (kW)','Ισχύς (kW)'],
 transmission:['Transmission','Κιβώτιο ταχυτήτων'],registration_country:['Registration country','Χώρα ταξινόμησης'],
 mileage_km:['Mileage (km)','Χιλιόμετρα'],modifications:['Modifications','Μετατροπές'],
 technical_notes:['Technical notes','Τεχνικές σημειώσεις'],
 hardware_number:['Hardware number (HW)','Αριθμός υλικού (HW)'],software_number:['Software number (SW)','Αριθμός λογισμικού (SW)'],
 ecu_type:['ECU type','Τύπος ECU'],license_plate:['Registration plate','Αριθμός εγγραφής'],
};

export default function FileOrderFitment({items=[],language='en',controlUnits=[],vehicleSnapshot=null,customerReport=null,readMethod=null}:{items:any[];language:string;controlUnits?:any[];vehicleSnapshot?:any;customerReport?:any;readMethod?:any}){
 const rows=items.filter(item=>item.fitment);
 const greek=language==='el';
 const customerDetails=vehicleSnapshot?[
  [greek?'Χώρα ταξινόμησης':'Registration country',vehicleSnapshot.registration_country],
  [greek?'Τροποποιήσεις':'Modifications',vehicleSnapshot.modifications],
  [greek?'Τεχνικές σημειώσεις πελάτη':'Customer technical notes',vehicleSnapshot.technical_details],
 ].filter(([,value])=>typeof value==='string'&&value.trim()):[];
 const reportedVehicle=customerReport?.vehicle||{};
 const reportedVehicleDetails=Object.entries(reportedVehicle).filter(([key,value])=>
  reportLabels[key]&&value!==''&&value!==null&&value!==undefined);
 const reportedUnits=customerReport?.control_units||[];
 if(!rows.length&&!controlUnits.length&&!vehicleSnapshot&&!reportedVehicleDetails.length&&!reportedUnits.length)return null;
 return <section className="file-order-fitment" data-testid="file-order-fitment">
  <h3>{greek?'Τεχνική λήψη και συμβατότητα':'Technical intake and fitment'}</h3>
  {vehicleSnapshot&&<p className="file-order-vehicle-snapshot" data-testid="file-order-vehicle-snapshot">
   {[vehicleSnapshot.make,vehicleSnapshot.model,vehicleSnapshot.year,vehicleSnapshot.engine&&(greek?'Κινητήρας ':'Engine ')+vehicleSnapshot.engine,vehicleSnapshot.transmission,vehicleSnapshot.fuel_type,vehicleSnapshot.mileage_km!=null?vehicleSnapshot.mileage_km+' km':null,vehicleSnapshot.ecu_identifier&&'ECU '+vehicleSnapshot.ecu_identifier,vehicleSnapshot.tcu_identifier&&'TCU '+vehicleSnapshot.tcu_identifier].filter(Boolean).join(' · ')}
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
  {readMethod?.name&&<p className="file-order-vehicle-snapshot" data-testid="file-order-read-method">{greek?'Μέθοδος ανάγνωσης: ':'Read method: '}{readMethod.name?.[language]||readMethod.name?.en||readMethod.code}</p>}
  {!!reportedVehicleDetails.length&&<div className="file-order-customer-details" data-testid="file-order-reported-vehicle">
   <h4>{greek?'Πρόσθετα στοιχεία που δήλωσε ο πελάτης':'Additional customer-reported details'}</h4>
   <dl>{reportedVehicleDetails.map(([key,value])=><div key={key}><dt>{reportLabels[key][greek?1:0]}</dt><dd>{String(value)}</dd></div>)}</dl>
  </div>}
  {!!reportedUnits.length&&<div className="file-order-customer-control-units" data-testid="file-order-reported-control-units">
   <h4>{greek?'Μονάδες ECU / TCU που δηλώθηκαν για την παραγγελία':'Order-reported ECU / TCU units'}</h4>
   {reportedUnits.map((unit:any,index:number)=><article key={index} data-testid={'file-order-reported-unit-'+index}>
    <strong>{(unit.unit_type||'other').toUpperCase()}{unit.manufacturer||unit.model?' · '+[unit.manufacturer,unit.model].filter(Boolean).join(' '):''}</strong>
    {!!unit.hardware_ids?.length&&<small>HW: {unit.hardware_ids.join(', ')}</small>}
    {!!unit.software_ids?.length&&<small>SW: {unit.software_ids.join(', ')}</small>}
    {!!unit.calibration_ids?.length&&<small>{greek?'Βαθμονόμηση: ':'Calibration: '}{unit.calibration_ids.join(', ')}</small>}
   </article>)}
  </div>}
  {!!controlUnits.length&&<div className="file-order-control-units" data-testid="file-order-control-units">
   <h4>{greek?'Καταχωρημένες μονάδες καταλόγου':'Catalogue control units'}</h4>
   {controlUnits.map(unit=><article key={unit.id} data-testid={'file-order-control-unit-'+unit.id}>
    <strong>{((unit.unit_type||'control').toUpperCase()+' · '+(unit.manufacturer||'')+' '+(unit.model||'')).trim()}</strong>
    <span>{greek?'Επαλήθευση: ':'Verification: '}{unit.verification_state||'needs_review'}</span>{unit.verification_state==='confirmed'&&<>{!!unit.read_methods?.length&&<small>{greek?'Ανάγνωση: ':'Read: '}{unit.read_methods.join(', ')}</small>}{!!unit.write_methods?.length&&<small>{greek?'Εγγραφή: ':'Write: '}{unit.write_methods.join(', ')}</small>}{(unit.verified_on||unit.source_reference)&&<small>{greek?'Επαληθεύτηκε: ':'Verified: '}{unit.verified_on||'—'}{unit.source_reference?' · '+unit.source_reference:''}</small>}</>}
    {!!unit.hardware_ids?.length&&<small>HW: {unit.hardware_ids.join(', ')}</small>}
    {!!unit.software_ids?.length&&<small>SW: {unit.software_ids.join(', ')}</small>}
    {!!unit.calibration_ids?.length&&<small>{greek?'Βαθμονόμηση: ':'Calibration: '}{unit.calibration_ids.join(', ')}</small>}
   </article>)}
  </div>}
  {!!rows.length&&<h4>{greek?'Έλεγχος συμβατότητας υπηρεσιών':'Service fitment review'}</h4>}
  {rows.map(item=>{const state=item.fitment.state||'needs_review';return <article key={item.id} data-testid={'file-order-fitment-'+item.id}>
   <strong>{typeof item.name==='string'?item.name:item.name?.[greek?'el':'en']||item.service_id}</strong>
   <span className={'fitment-state fitment-state-'+state}>{labels[state]?.[greek?1:0]||state}</span>
   <p>{explanations[state]?.[greek?1:0]||explanations.needs_review[greek?1:0]}</p>
  </article>;})}
 </section>;
}
