const minorAmount=value=>Number.isSafeInteger(value)?value:null;

export function shopOrderLineTotalMinor(item={}){
 const saved=minorAmount(item.line_total_minor);
 if(saved!==null)return saved;
 const unit=minorAmount(item.unit_price_minor??item.price_minor);
 const quantity=Number(item.quantity);
 const discount=minorAmount(item.discount_minor??0);
 if(unit===null||!Number.isSafeInteger(quantity)||quantity<0||discount===null)return null;
 const total=unit*quantity-discount;
 return Number.isSafeInteger(total)?total:null;
}

export function shopOrderAddressLines(address){
 if(!address||typeof address!=='object'||Array.isArray(address))return [];
 const postalCity=[address.postal_code,address.city].filter(value=>typeof value==='string'&&value.trim()).join(' ');
 return [address.name,address.company,address.line1,address.line2,postalCity,address.region,address.country_name||address.country]
  .filter(value=>typeof value==='string').map(value=>value.trim()).filter(Boolean);
}
