export function currencyDigits(currency:string){
 if(!/^[A-Z]{3}$/.test(currency))throw new Error('Enter a three-letter currency code.');
 return new Intl.NumberFormat('en',{style:'currency',currency}).resolvedOptions().maximumFractionDigits;
}
export function parseQuotedCost(value:string,currency:string):number|null{
 if(!value.trim())return null;
 const digits=currencyDigits(currency),match=/^(0|[1-9]\d*)(?:\.(\d+))?$/.exec(value.trim());
 if(!match||(match[2]||'').length>digits)throw new Error('Enter a valid quoted cost without rounding.');
 const amount=Number(match[1]+(match[2]||'').padEnd(digits,'0'));
 if(!Number.isSafeInteger(amount)||amount>10000000000)throw new Error('Quoted cost is too large.');
 return amount;
}
export function quotedCostInput(amount:number|null,currency:string){
 return amount===null||amount===undefined?'':(amount/(10**currencyDigits(currency))).toFixed(currencyDigits(currency));
}
export function quotedCostLabel(amount:number|null,currency:string,language:string){
 return amount===null||amount===undefined?'—':new Intl.NumberFormat(language==='el'?'el-CY':'en-IE',{style:'currency',currency}).format(amount/(10**currencyDigits(currency)));
}
