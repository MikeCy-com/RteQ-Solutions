import VehicleReference from './VehicleReference';
import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {api} from '../api';
import {useApp} from '../context';
import {Field,Badge,Notice} from './Elements';

type Props={enabled:boolean;services:any[];language:string;vehicleType?:string;onChange:(fitment:any)=>void};
const states:Record<string,[string,string]>={
 confirmed:['Fitment verified','Η συμβατότητα επαληθεύτηκε'],needs_review:['Review required','Απαιτείται έλεγχος'],
 unsupported:['Not supported','Δεν υποστηρίζεται'],restricted:['Restricted','Περιορισμένο'],
};

export default function CatalogFitmentSelector({enabled,services,language,vehicleType:vehicleTypeValue='',onChange}:Props){
 const vehicleType=vehicleTypeValue||'';
 const{local,error}=useApp();
 const[makes,setMakes]=useState<any[]>([]),[models,setModels]=useState<any[]>([]),[variants,setVariants]=useState<any[]>([]),[units,setUnits]=useState<any[]>([]),[compatibility,setCompatibility]=useState<Record<string,any>>({});
 const[makeId,setMakeId]=useState(''),[modelId,setModelId]=useState(''),[variantId,setVariantId]=useState(''),[unitIds,setUnitIds]=useState<string[]>([]);
 const serviceKey=services.map(service=>service.id).sort().join(',');
 const unitKey=[...unitIds].sort().join(',');

 useResourceEffect(()=>{
  if(!enabled||!vehicleType){setMakes([]);setModels([]);setVariants([]);setUnits([]);setCompatibility({});setMakeId('');setModelId('');setVariantId('');setUnitIds([]);return;}
  setMakeId('');setModelId('');setVariantId('');setUnitIds([]);setMakes([]);setModels([]);setVariants([]);setUnits([]);setCompatibility({});
  let active=true;api(`/tuning-catalog/public/vehicle-makes?vehicle_type=${encodeURIComponent(vehicleType)}`).then(rows=>{if(active)setMakes(rows);}).catch(error);return()=>{active=false;};
 },[enabled,vehicleType]);
 useResourceEffect(()=>{
  if(!enabled||!makeId){setModels([]);return;}
  setModels([]);let active=true;api(`/tuning-catalog/public/vehicle-models?make_id=${encodeURIComponent(makeId)}&vehicle_type=${encodeURIComponent(vehicleType)}`).then(rows=>{if(active)setModels(rows);}).catch(error);return()=>{active=false;};
 },[enabled,makeId,vehicleType]);
 useResourceEffect(()=>{
  if(!enabled||!modelId){setVariants([]);return;}
  setVariants([]);let active=true;api(`/tuning-catalog/public/vehicle-variants?model_id=${encodeURIComponent(modelId)}`).then(rows=>{if(active)setVariants(rows);}).catch(error);return()=>{active=false;};
 },[enabled,modelId]);
 useResourceEffect(()=>{
  if(!enabled||!variantId){setUnits([]);setCompatibility({});return;}
  setUnits([]);let active=true;api(`/tuning-catalog/public/control-units?variant_id=${encodeURIComponent(variantId)}`).then(rows=>{if(active)setUnits(rows);}).catch(error);return()=>{active=false;};
 },[enabled,variantId]);
 useResourceEffect(()=>{
  if(!enabled||!variantId||!serviceKey){setCompatibility({});return;}
  let active=true;setCompatibility({});const ids=serviceKey.split(',');
  const aggregate=(rows:any[])=>{
   const states=rows.map(row=>row?.state||'needs_review');
   const state=states.includes('restricted')?'restricted':states.includes('unsupported')?'unsupported':states.every(value=>value==='confirmed')?'confirmed':'needs_review';
   const verified=rows.map(row=>row?.verified_on).filter(Boolean);
   const confidence=rows.map(row=>row?.confidence).filter((value:any)=>value!==null&&value!==undefined);
   return {state,verified_on:state==='confirmed'&&verified.length?verified.sort()[0]:null,
    confidence:state==='confirmed'&&confidence.length?Math.min(...confidence):null,
    message:rows.find(row=>row?.message)?.message,control_units:unitIds.map((id,index)=>({id,state:states[index]||'needs_review'}))};
  };
  api('/tuning-catalog/public/compatibility-batch','POST',{service_ids:ids,variant_id:variantId,control_unit_ids:unitIds})
   .then((rows:any[])=>{if(active)setCompatibility(Object.fromEntries(ids.map(id=>[id,aggregate(rows.map(row=>row[id]))])));})
   .catch(failure=>{if(active)error(failure);});
  return()=>{active=false;};
 },[enabled,variantId,unitKey,serviceKey]);

 const make=makes.find(row=>row.id===makeId),model=models.find(row=>row.id===modelId),variant=variants.find(row=>row.id===variantId);
 const localized=(state:string)=>states[state]?.[language==='el'?1:0]||state;
 const setFitment=(nextVariantId:string,nextUnitIds:string[])=>{
  const nextVariant=variants.find(row=>row.id===nextVariantId);
  onChange({vehicle_type:vehicleType||null,catalog_variant_id:nextVariant?.id||null,control_unit_id:nextUnitIds[0]||null,control_unit_ids:nextUnitIds,
   vehicleLabel:nextVariant?[make?.name,model?.name,nextVariant.name].filter(Boolean).join(' '):'',
   ecuLabel:nextVariant?.engine_code||'',resetNames:!nextVariant,clearVehicle:!nextVariant});
 };
 const updateControlUnits=(id:string,checked:boolean)=>{
  const next=checked?[...unitIds,id]:unitIds.filter(value=>value!==id);
  setUnitIds(next);setFitment(variantId,next);
 };
 return <section className="catalog-fitment-selector" data-testid="catalog-fitment-selector">
  <h3>{language==='el'?'Επαληθευμένη εφαρμογή οχήματος':'Verified vehicle fitment'}</h3>
  {!vehicleType&&<Notice>{language==='el'?'Επιλέξτε τύπο οχήματος για να φορτωθούν οι αντίστοιχες μάρκες.':'Choose a vehicle type to load catalogue makes for that vehicle class.'}</Notice>}  <div className="form-grid">
   <Field label={language==='el'?'Τύπος οχήματος':'Vehicle type'}><select data-testid="fitment-vehicle-type" value={vehicleType} onChange={e=>{const type=e.target.value;setMakeId('');setModelId('');setVariantId('');setUnitIds([]);onChange({vehicle_type:type||null,catalog_variant_id:null,control_unit_id:null,control_unit_ids:[],resetNames:true,clearVehicle:true});}}><option value="">—</option>{[['car','Car','Αυτοκίνητο'],['van','Van','Βαν'],['truck','Truck','Φορτηγό'],['bus','Bus','Λεωφορείο'],['motorcycle','Motorcycle','Μοτοσικλέτα'],['agricultural','Agricultural','Γεωργικό'],['marine','Marine','Θαλάσσιο'],['construction','Construction','Κατασκευαστικά'],['industrial','Industrial','Βιομηχανικά'],['atv','ATV','ATV'],['other','Other','Άλλο']].map(([id,en,el])=><option key={id} value={id}>{language==='el'?el:en}</option>)}</select></Field>
   <Field label={language==='el'?'Μάρκα':'Make'}><select data-testid="fitment-make" disabled={!vehicleType} value={makeId} onChange={e=>{const id=e.target.value;setMakeId(id);setModelId('');setVariantId('');setUnitIds([]);setFitment('',[]);}}><option value="">—</option>{makes.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
   <Field label={language==='el'?'Μοντέλο':'Model'}><select data-testid="fitment-model" value={modelId} disabled={!makeId} onChange={e=>{const id=e.target.value;setModelId(id);setVariantId('');setUnitIds([]);const name=models.find(row=>row.id===id)?.name;
    onChange({vehicle_type:vehicleType,catalog_variant_id:null,control_unit_id:null,control_unit_ids:[],resetNames:!id,clearVehicle:!id,vehicleLabel:id?[make?.name,name].filter(Boolean).join(' '):'',catalogMake:make?.name,catalogModel:name});}}><option value="">—</option>{models.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
   <Field label={language==='el'?'Έκδοση οχήματος':'Vehicle variant'}><select data-testid="fitment-variant" value={variantId} disabled={!modelId} onChange={e=>{const id=e.target.value;setVariantId(id);setUnitIds([]);const next=variants.find(row=>row.id===id);onChange({vehicle_type:vehicleType||null,catalog_variant_id:id||null,control_unit_id:null,control_unit_ids:[],vehicleLabel:next?[make?.name,model?.name,next.name].filter(Boolean).join(' '):'',ecuLabel:next?.engine_code||'',clearVehicle:!next});}}><option value="">—</option>{variants.map(row=><option key={row.id} value={row.id}>{[row.generation,row.name,row.model_year_start&&`${row.model_year_start}–${row.model_year_end||'current'}`,row.engine_code].filter(Boolean).join(' · ')}</option>)}</select></Field>
  </div>
  <Field label={language==='el'?'Μονάδες ECU / TCU (επιλέξτε όλες)':'ECU / TCU control units (select all that apply)'}>
   <div className="fitment-control-units" data-testid="fitment-control-units">
    {units.map(row=><label key={row.id}><input type="checkbox" data-testid={`fitment-control-unit-${row.id}`} disabled={!variantId} checked={unitIds.includes(row.id)} onChange={e=>updateControlUnits(row.id,e.target.checked)}/><span><strong>{`${row.unit_type.toUpperCase()} · ${row.manufacturer} ${row.model||''}`.trim()}</strong><small>{language==='el'?'Επαλήθευση: ':'Verification: '}{row.verification_state}{row.hardware_ids?.length?` · HW ${row.hardware_ids.join(', ')}`:''}{row.software_ids?.length?` · SW ${row.software_ids.join(', ')}`:''}</small>{row.verification_state==='confirmed'&&<small>{row.read_methods?.length?(language==='el'?'Ανάγνωση: ':'Read: ')+row.read_methods.join(', '):''}{row.read_methods?.length&&row.write_methods?.length?' · ':''}{row.write_methods?.length?(language==='el'?'Εγγραφή: ':'Write: ')+row.write_methods.join(', '):''}</small>}{row.verification_state==='confirmed'&&(row.verified_on||row.source_reference)&&<small>{language==='el'?'Επαληθεύτηκε: ':'Verified: '}{row.verified_on||'—'}{row.source_reference?' · '+row.source_reference:''}</small>}</span></label>)}
    {variantId&&!units.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένες μονάδες ECU/TCU για αυτή την έκδοση.':'No ECU/TCU records are available for this variant.'}</small>}
   </div>
  </Field>
  {make&&model&&<VehicleReference key={model.id} make={make.name} model={model.name} el={language==='el'}/>}
  {makeId&&!models.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένα μοντέλα για αυτή τη μάρκα.':'No catalogue models are available for this make.'}</small>}
  {modelId&&!variants.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένες εκδόσεις για αυτό το μοντέλο.':'No catalogue variants are available for this model.'}</small>}
  {!variantId&&<Notice>{language==='el'?'Μπορείτε να αποθηκεύσετε πρόχειρη παραγγελία με χειροκίνητα στοιχεία. Η υποβολή παραμένει κλειστή μέχρι να επιλεγεί και να επαληθευτεί εφαρμογή.':'You can save a draft with manual details. Submission stays gated until a catalogue fitment is selected and verified.'}</Notice>}
  {variantId&&<div className="fitment-service-results" data-testid="fitment-service-results">{services.map(service=>{const result=compatibility[service.id];return <article key={service.id} data-testid={`fitment-result-${service.id}`}><strong>{local(service.name)}</strong>{result?<Badge value={localized(result.state)}/>:<small>{language==='el'?'Έλεγχος εφαρμογής…':'Checking fitment…'}</small>}</article>;})}</div>}
 </section>;
}
