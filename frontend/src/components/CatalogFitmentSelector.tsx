import React,{useState} from 'react';
import {useResourceEffect} from '../hooks';
import {api} from '../api';
import {useApp} from '../context';
import {Field,Badge,Notice} from './Elements';

type Props={enabled:boolean;services:any[];language:string;onChange:(fitment:any)=>void};
const states:Record<string,[string,string]>={
 confirmed:['Fitment verified','Η συμβατότητα επαληθεύτηκε'],needs_review:['Review required','Απαιτείται έλεγχος'],
 unsupported:['Not supported','Δεν υποστηρίζεται'],restricted:['Restricted','Περιορισμένο'],
};

export default function CatalogFitmentSelector({enabled,services,language,onChange}:Props){
 const{local,error}=useApp();
 const[makes,setMakes]=useState<any[]>([]),[models,setModels]=useState<any[]>([]),[variants,setVariants]=useState<any[]>([]),[units,setUnits]=useState<any[]>([]),[compatibility,setCompatibility]=useState<Record<string,any>>({});
 const[makeId,setMakeId]=useState(''),[modelId,setModelId]=useState(''),[variantId,setVariantId]=useState(''),[unitId,setUnitId]=useState('');
 const serviceKey=services.map(service=>service.id).sort().join(',');

 useResourceEffect(()=>{
  if(!enabled){setMakes([]);setModels([]);setVariants([]);setUnits([]);setCompatibility({});setMakeId('');setModelId('');setVariantId('');setUnitId('');return;}
  let active=true;api('/tuning-catalog/public/vehicle-makes').then(rows=>{if(active)setMakes(rows);}).catch(error);return()=>{active=false;};
 },[enabled]);
 useResourceEffect(()=>{
  if(!enabled||!makeId){setModels([]);return;}
  let active=true;api(`/tuning-catalog/public/vehicle-models?make_id=${encodeURIComponent(makeId)}`).then(rows=>{if(active)setModels(rows);}).catch(error);return()=>{active=false;};
 },[enabled,makeId]);
 useResourceEffect(()=>{
  if(!enabled||!modelId){setVariants([]);return;}
  let active=true;api(`/tuning-catalog/public/vehicle-variants?model_id=${encodeURIComponent(modelId)}`).then(rows=>{if(active)setVariants(rows);}).catch(error);return()=>{active=false;};
 },[enabled,modelId]);
 useResourceEffect(()=>{
  if(!enabled||!variantId){setUnits([]);setCompatibility({});return;}
  let active=true;api(`/tuning-catalog/public/control-units?variant_id=${encodeURIComponent(variantId)}`).then(rows=>{if(active)setUnits(rows);}).catch(error);return()=>{active=false;};
 },[enabled,variantId]);
 useResourceEffect(()=>{
  if(!enabled||!variantId||!serviceKey){setCompatibility({});return;}
  let active=true;const ids=serviceKey.split(',');
  Promise.all(ids.map(async serviceId=>[serviceId,await api(`/tuning-catalog/public/compatibility?service_id=${encodeURIComponent(serviceId)}&variant_id=${encodeURIComponent(variantId)}${unitId?`&control_unit_id=${encodeURIComponent(unitId)}`:''}`)] as const))
   .then(rows=>{if(active)setCompatibility(Object.fromEntries(rows));}).catch(error);
  return()=>{active=false;};
 },[enabled,variantId,unitId,serviceKey]);

 const make=makes.find(row=>row.id===makeId),model=models.find(row=>row.id===modelId),variant=variants.find(row=>row.id===variantId);
 const localized=(state:string)=>states[state]?.[language==='el'?1:0]||state;
 const setFitment=(nextVariantId:string,nextUnitId:string)=>{
  const nextVariant=variants.find(row=>row.id===nextVariantId);
  onChange({catalog_variant_id:nextVariant?.id||null,control_unit_id:nextUnitId||null,
   vehicleLabel:nextVariant?[make?.name,model?.name,nextVariant.name].filter(Boolean).join(' '):'',
   ecuLabel:nextVariant?.engine_code||'',clearVehicle:!nextVariant});
 };
 return <section className="catalog-fitment-selector" data-testid="catalog-fitment-selector">
  <h3>{language==='el'?'Επαληθευμένη εφαρμογή οχήματος':'Verified vehicle fitment'}</h3>
  <div className="form-grid">
   <Field label={language==='el'?'Μάρκα':'Make'}><select data-testid="fitment-make" value={makeId} onChange={e=>{const id=e.target.value;setMakeId(id);setModelId('');setVariantId('');setUnitId('');setFitment('','');}}><option value="">—</option>{makes.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
   <Field label={language==='el'?'Μοντέλο':'Model'}><select data-testid="fitment-model" value={modelId} disabled={!makeId} onChange={e=>{setModelId(e.target.value);setVariantId('');setUnitId('');setFitment('','');}}><option value="">—</option>{models.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
   <Field label={language==='el'?'Έκδοση οχήματος':'Vehicle variant'}><select data-testid="fitment-variant" value={variantId} disabled={!modelId} onChange={e=>{const id=e.target.value;setVariantId(id);setUnitId('');const next=variants.find(row=>row.id===id);onChange({catalog_variant_id:id||null,control_unit_id:null,vehicleLabel:next?[make?.name,model?.name,next.name].filter(Boolean).join(' '):'',ecuLabel:next?.engine_code||'',clearVehicle:!next});}}><option value="">—</option>{variants.map(row=><option key={row.id} value={row.id}>{[row.generation,row.name,row.model_year_start&&`${row.model_year_start}–${row.model_year_end||'current'}`,row.engine_code].filter(Boolean).join(' · ')}</option>)}</select></Field>
   <Field label="ECU / TCU"><select data-testid="fitment-control-unit" value={unitId} disabled={!variantId} onChange={e=>{setUnitId(e.target.value);setFitment(variantId,e.target.value);}}><option value="">{language==='el'?'Δεν έχει προσδιοριστεί':'Not specified'}</option>{units.map(row=><option key={row.id} value={row.id}>{`${row.unit_type.toUpperCase()} · ${row.manufacturer} ${row.model||''} · ${row.verification_state}`}</option>)}</select></Field>
  </div>
  {makeId&&!models.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένα μοντέλα για αυτή τη μάρκα.':'No catalogue models are available for this make.'}</small>}
  {modelId&&!variants.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένες εκδόσεις για αυτό το μοντέλο.':'No catalogue variants are available for this model.'}</small>}
  {!variantId&&<Notice>{language==='el'?'Μπορείτε να αποθηκεύσετε πρόχειρη παραγγελία με χειροκίνητα στοιχεία. Η υποβολή παραμένει κλειστή μέχρι να επιλεγεί και να επαληθευτεί εφαρμογή.':'You can save a draft with manual details. Submission stays gated until a catalogue fitment is selected and verified.'}</Notice>}
  {variantId&&<div className="fitment-service-results" data-testid="fitment-service-results">{services.map(service=>{const result=compatibility[service.id];return <article key={service.id} data-testid={`fitment-result-${service.id}`}><strong>{local(service.name)}</strong>{result?<Badge value={localized(result.state)}/>:<small>{language==='el'?'Έλεγχος εφαρμογής…':'Checking fitment…'}</small>}</article>;})}</div>}
  {variant&&!units.length&&<small className="fitment-catalog-empty">{language==='el'?'Δεν υπάρχουν καταχωρημένες μονάδες ECU/TCU για αυτή την έκδοση.':'No ECU/TCU records are available for this variant.'}</small>}
 </section>;
}
