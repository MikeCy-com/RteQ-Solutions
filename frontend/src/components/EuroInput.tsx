import React,{useState} from 'react';

// Keep ledger and provider values integral. Parse the digits without floating-point multiplication.
export function parseEuro(text:string):string|null{
 if(text==='')return '';
 const parts=/^([0-9]{1,13})(?:[.,]([0-9]{0,2}))?$/.exec(text);
 if(!parts)return null;
 return (parts[1]+(parts[2]||'').padEnd(2,'0')).replace(/^0+(?=\d)/,'');
}

export function decimalAmount(value?:string|number|null){
 if(value==null||value==='')return '';
 const digits=String(value).padStart(3,'0');
 return digits.slice(0,-2)+'.'+digits.slice(-2);
}

type Props=Omit<React.InputHTMLAttributes<HTMLInputElement>,'value'|'onChange'|'type'> & {
 value?:string|number|null; onMinor:(digits:string)=>void; currency?:string; maxMinor?:number; minMinor?:number;
};
export default function EuroInput({value,onMinor,currency='EUR',maxMinor=Number.MAX_SAFE_INTEGER,minMinor=0,...props}:Props){
 const [edit,setEdit]=useState<{raw:string;stored:string}|null>(null);
 const stored=String(value??'');
 const display=edit&&(edit.stored===stored||(edit.raw===''&&stored==='0'))?edit.raw:decimalAmount(value);
 const unit=currency&&currency!=='EUR'?currency:'€';
 const parse=(raw:string)=>{
  const digits=parseEuro(raw);
  if(digits===null||digits!==''&&(Number(digits)>maxMinor||Number(digits)<minMinor))return null;
  return digits;
 };
 const invalid=parse(display)===null;
 return <span className="rq-amount">
  <span aria-hidden="true">{unit}</span>
  <input {...props} type="text" inputMode="decimal" aria-invalid={invalid} value={display}
    placeholder={props.placeholder||'0.00'} onChange={event=>{
      const raw=event.target.value,digits=parse(raw);
      event.target.setCustomValidity(digits===null?unit+' 12.34 / 12,34':'');
      setEdit({raw,stored:digits??stored});
      if(digits!==null)onMinor(digits);
    }} onBlur={()=>{if(!invalid)setEdit(null);}}
    ref={node=>node?.setCustomValidity(invalid?unit+' 12.34 / 12,34':'')}/>
  {invalid&&<small role="alert">{unit} 12.34 / 12,34</small>}
 </span>;
}
