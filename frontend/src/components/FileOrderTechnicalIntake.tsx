import React from 'react';
import {Button,Field} from './Elements';
import {hasTechnicalIntakeData} from '../file-order-technical-intake';
export {hasTechnicalIntakeData};

const emptyVehicle=()=>({vehicle_type:null,make:'',model:'',generation:'',model_year:null,production_year:null,market:'',
 body_style:'',drivetrain:'',fuel_type:'',displacement_cc:null,engine_code:'',cylinders:null,power_kw:null,transmission:'',
 registration_country:'',mileage_km:null,modifications:'',technical_notes:''});
const emptyUnit=()=>({unit_type:'ecu',manufacturer:'',model:'',hardware_ids:[],software_ids:[],calibration_ids:[]});
const splitIdentifiers=(value:string)=>value.split(/[\n,;]+/).map(item=>item.trim()).filter(Boolean);

type Props={value:any;language:string;onChange:(value:any)=>void;readMethods?:any[]};

export default function FileOrderTechnicalIntake({value,language,onChange,readMethods=[]}:Props){
 const greek=language==='el';
 const current={vehicle:{...emptyVehicle(),...(value?.vehicle||{})},control_units:value?.control_units||[]};
 const vehicle=current.vehicle;
 const otherToolSelected=readMethods.some(method=>method.status==='active'&&method.id===vehicle.read_method_id&&method.code==='other-tool');
 const labels:Record<string,string>=greek?{
  vehicle_type:'Τύπος οχήματος',make:'Μάρκα',model:'Μοντέλο',generation:'Γενιά / έκδοση',model_year:'Έτος μοντέλου',
  production_year:'Έτος κατασκευής',market:'Αγορά',body_style:'Αμάξωμα',drivetrain:'Κίνηση',fuel_type:'Καύσιμο',
  displacement_cc:'Κυβισμός (cc)',engine_code:'Κωδικός κινητήρα',cylinders:'Κύλινδροι',power_kw:'Ισχύς (kW)',
  transmission:'Κιβώτιο ταχυτήτων',registration_country:'Χώρα ταξινόμησης (κωδικός)',mileage_km:'Χιλιόμετρα',
  modifications:'Μετατροπές',technical_notes:'Τεχνικές σημειώσεις',manufacturer:'Κατασκευαστής μονάδας',
  model_unit:'Μοντέλο μονάδας',hardware_ids:'Αναγνωριστικά υλικού',software_ids:'Αναγνωριστικά λογισμικού',
  calibration_ids:'Αναγνωριστικά βαθμονόμησης',unit_type:'Τύπος μονάδας',
   hardware_number:'Αριθμός υλικού (HW)',software_number:'Αριθμός λογισμικού (SW)',ecu_type:'Τύπος ECU',
   license_plate:'Αριθμός εγγραφής',read_method_id:'Μέθοδος ανάγνωσης',other_read_tool_name:'Όνομα άλλου εργαλείου',
 }:{
  vehicle_type:'Vehicle type',make:'Make',model:'Model',generation:'Generation / variant',model_year:'Model year',
  production_year:'Production year',market:'Market',body_style:'Body style',drivetrain:'Drivetrain',fuel_type:'Fuel type',
  displacement_cc:'Displacement (cc)',engine_code:'Engine code',cylinders:'Cylinders',power_kw:'Power (kW)',
  transmission:'Transmission',registration_country:'Registration country code',mileage_km:'Mileage (km)',
  modifications:'Modifications',technical_notes:'Technical notes',manufacturer:'Unit manufacturer',
  model_unit:'Unit model',hardware_ids:'Hardware identifiers',software_ids:'Software identifiers',
  calibration_ids:'Calibration identifiers',unit_type:'Unit type',
   hardware_number:'Hardware number (HW)',software_number:'Software number (SW)',ecu_type:'ECU type',
   license_plate:'Registration plate',read_method_id:'Read method',other_read_tool_name:'Other tool name',
 };
 const updateVehicle=(key:string,next:any)=>onChange({...current,vehicle:{...vehicle,[key]:next}});
 const updateUnit=(index:number,key:string,next:any)=>onChange({...current,control_units:current.control_units.map((unit:any,i:number)=>i===index?{...unit,[key]:next}:unit)});
 const integer=(key:string)=> (event:React.ChangeEvent<HTMLInputElement>)=>updateVehicle(key,event.target.value===''?null:Number(event.target.value));
 const text=(key:string)=><Field key={key} label={labels[key]}><input data-testid={`file-intake-${key}`} value={vehicle[key]??''} onChange={event=>updateVehicle(key,event.target.value)}/></Field>;
 const number=(key:string,min:number,max:number)=><Field key={key} label={labels[key]}><input data-testid={`file-intake-${key}`} type="number" min={min} max={max} value={vehicle[key]??''} onChange={integer(key)}/></Field>;
 return <section className="file-technical-intake" data-testid="file-technical-intake">
  <h3>{greek?'Πρόσθετα τεχνικά στοιχεία οχήματος':'Additional vehicle details'}</h3>
  <p>{greek?'Αυτά είναι στοιχεία που αναφέρει ο πελάτης. Δεν επιβεβαιώνουν συμβατότητα.':'These details are customer reported and do not confirm compatibility.'}</p>
  <div className="file-intake-essential form-grid" data-testid="file-intake-ecu-details">
   {(['hardware_number','software_number','ecu_type','license_plate'] as const).map(key=>
    <Field key={key} label={labels[key]}><input data-testid={`file-intake-${key}`} maxLength={key==='license_plate'?32:160} value={vehicle[key]||''} onChange={event=>updateVehicle(key,event.target.value)}/></Field>)}
   <Field label={labels.read_method_id}><select data-testid="file-intake-read-method" value={vehicle.read_method_id||''} onChange={event=>onChange({...current,vehicle:{...vehicle,read_method_id:event.target.value,other_read_tool_name:''}})}>
    <option value="">{greek?'Επιλέξτε μέθοδο ανάγνωσης':'Select read method'}</option>
    {readMethods.filter(method=>method.status==='active').map(method=><option key={method.id} value={method.id}>{method.name?.[greek?'el':'en']||method.name?.en||method.code}</option>)}
   </select><small>{greek?'Οι μέθοδοι ορίζονται από το RTEQ. Αν δεν γνωρίζετε, αφήστε το κενό.':'Managed by RTEQ. If unknown, leave this blank for technician review.'}</small></Field>
   {otherToolSelected&&<Field label={labels.other_read_tool_name}><input data-testid="file-intake-other-read-tool" required maxLength={120} placeholder={greek?'Π.χ. συγκεκριμένη συσκευή':'e.g. specific diagnostic device'} value={vehicle.other_read_tool_name||''} onChange={event=>updateVehicle('other_read_tool_name',event.target.value)}/></Field>}

  </div>
  <details className="file-intake-advanced"><summary>{greek?'Περισσότερες προδιαγραφές οχήματος':'More vehicle specifications'}</summary>
  <div className="form-grid">
   <Field label={labels.vehicle_type}><select data-testid="file-intake-vehicle_type" value={vehicle.vehicle_type||''} onChange={event=>updateVehicle('vehicle_type',event.target.value||null)}><option value="">—</option>{[['car','Car','Αυτοκίνητο'],['van','Van','Βαν'],['truck','Truck','Φορτηγό'],['bus','Bus','Λεωφορείο'],['motorcycle','Motorcycle','Μοτοσικλέτα'],['agricultural','Agricultural','Γεωργικό'],['marine','Marine','Θαλάσσιο'],['construction','Construction','Κατασκευαστικά'],['industrial','Industrial','Βιομηχανικά'],['atv','ATV','ATV'],['other','Other','Άλλο']].map(([id,en,el])=><option key={id} value={id}>{greek?el:en}</option>)}</select></Field>
   {['make','model','generation','model_year','production_year','market','body_style','drivetrain','fuel_type','displacement_cc','engine_code','cylinders','power_kw','transmission','registration_country','mileage_km'].map(key=>
    ['model_year','production_year'].includes(key)?number(key,1886,2100):key==='displacement_cc'?number(key,0,20000):key==='cylinders'?number(key,0,32):key==='power_kw'?number(key,0,5000):key==='mileage_km'?number(key,0,2000000):text(key))}
   <Field label={labels.modifications}><textarea data-testid="file-intake-modifications" maxLength={2000} value={vehicle.modifications||''} onChange={event=>updateVehicle('modifications',event.target.value)}/></Field>
   <Field label={labels.technical_notes}><textarea data-testid="file-intake-technical_notes" maxLength={2000} value={vehicle.technical_notes||''} onChange={event=>updateVehicle('technical_notes',event.target.value)}/></Field>
  </div></details>
  <div className="file-reported-control-units">
   <h4>{greek?'Μονάδες ECU / TCU όπως τις αναφέρει ο πελάτης':'Customer reported ECU / TCU units'}</h4>
   {current.control_units.map((unit:any,index:number)=><fieldset key={index} data-testid={`file-intake-unit-${index}`}>
    <legend>{greek?'Μονάδα':'Unit'} {index+1}</legend>
    <div className="form-grid">
     <Field label={labels.unit_type}><select data-testid={`file-intake-unit-type-${index}`} value={unit.unit_type||'ecu'} onChange={event=>updateUnit(index,'unit_type',event.target.value)}>{[['ecu','ECU'],['tcu','TCU'],['other',greek?'Άλλο':'Other']].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field>
     {(['manufacturer','model'] as const).map((key)=><Field key={key} label={labels[key==='model'?'model_unit':'manufacturer']}><input data-testid={`file-intake-unit-${index}-${key}`} maxLength={120} value={unit[key]||''} onChange={event=>updateUnit(index,key,event.target.value)}/></Field>)}
     {(['hardware_ids','software_ids','calibration_ids'] as const).map(key=><Field key={key} label={labels[key]}><textarea data-testid={`file-intake-unit-${index}-${key}`} maxLength={2000} value={(unit[key]||[]).join(', ')} onChange={event=>updateUnit(index,key,splitIdentifiers(event.target.value))}/></Field>)}
    </div>
   <Button type="button" variant="secondary small" data-testid={`file-intake-remove-unit-${index}`} onClick={()=>onChange({...current,control_units:current.control_units.filter((_:any,i:number)=>i!==index)})}>{greek?'Αφαίρεση μονάδας':'Remove unit'}</Button>
   </fieldset>)}
   <Button type="button" variant="secondary small" data-testid="file-intake-add-unit" disabled={current.control_units.length>=20} onClick={()=>onChange({...current,control_units:[...current.control_units,emptyUnit()]})}>{greek?'Προσθήκη μονάδας':'Add ECU / TCU unit'}</Button>
  </div>
 </section>;
}
