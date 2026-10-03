import React from 'react';
import {AlertCircle} from 'lucide-react';
import {useApp} from '../context';
export const InlineError=({error,id='form-error'}:{error:any;id?:string})=>{
 const{config,language}=useApp();if(!error)return null;
 const message=config.labels?.[language]?.['error.'+error.code]||error.message||String(error);
 return <div className="inline-form-error" role="alert" data-testid={id}><AlertCircle size={18}/><div><strong>{message}</strong>{error.details?.length>0&&<ul>{error.details.map((x:any,i:number)=><li key={i} data-testid={`${id}-detail-${i}`}>{x.field}: {x.message}</li>)}</ul>}</div></div>;
};