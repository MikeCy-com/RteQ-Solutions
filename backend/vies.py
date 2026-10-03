"""Official EC lookup only. Provider evidence is server-owned, never trusted from a browser."""
import os,re,asyncio
from datetime import datetime,timezone,timedelta
import httpx
from fastapi import APIRouter,Depends
from pydantic import Field
from core import db,Input,Result,document,now,fail,require,audit,rate_limit,digest
from auth import current_user

router=APIRouter(prefix='/crm')
COUNTRIES='AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW'.split()
VIES_COUNTRIES='AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK XI'.split()
_lock=asyncio.Lock()

def normalize_vat(country,number):
    country=country.upper().strip()
    if country=='GR':country='EL'
    if country not in VIES_COUNTRIES:fail(422,'VIES_COUNTRY_UNSUPPORTED','Select an EU VIES country or Northern Ireland (XI). GB is not supported by VIES.')
    number=re.sub(r'[\s.\-/]','',number).upper()
    if country=='EL' and number.startswith('GR'):number=number[2:]
    elif number.startswith(country):number=number[2:]
    elif len(number)>2 and number[:2] in VIES_COUNTRIES+['GR','GB']:
        fail(422,'VAT_COUNTRY_MISMATCH','The VAT prefix does not match the selected country.')
    if not re.fullmatch(r'[A-Z0-9]{2,20}',number):fail(422,'INVALID_VAT_FORMAT','Enter a VAT number using letters and digits, without a different country prefix.')
    return country,number

def supplied(value,max_length=1000):
    if not isinstance(value,str):return ''
    text=value.strip()
    return '' if text in ('---','--','-','N/A','n/a') else text[:max_length]

async def check_provider(country,vat):
    """Bounded, non-retrying production request; caller cache limits repeated checks."""
    endpoint=os.environ['VIES_API_URL']
    # Never allow a test-service URL to create production verification evidence.
    if 'check-vat-test-service' in endpoint:
        return {'state':'unavailable','error_code':'TEST_ENDPOINT_REJECTED'}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8,connect=3),follow_redirects=False) as client:
            async with client.stream('POST',endpoint,json={'countryCode':country,'vatNumber':vat},headers={'Accept':'application/json'}) as response:
                payload=bytearray()
                async for part in response.aiter_bytes():
                    payload.extend(part)
                    if len(payload)>64000:return {'state':'unavailable','error_code':'INVALID_PROVIDER_RESPONSE'}
                import json
                result=json.loads(payload)
        if not isinstance(result,dict):return {'state':'unavailable','error_code':'INVALID_PROVIDER_RESPONSE'}
        errors=result.get('errorWrappers') or []
        if errors or result.get('actionSucceed') is False or response.status_code!=200:
            code=errors[0].get('error','SERVICE_UNAVAILABLE') if errors and isinstance(errors[0],dict) else 'HTTP_'+str(response.status_code)
            return {'state':'input_error' if code in ('INVALID_INPUT','INVALID_REQUESTER_INFO') else 'unavailable','error_code':str(code)[:100]}
        if not isinstance(result.get('valid'),bool):return {'state':'unavailable','error_code':'INVALID_PROVIDER_RESPONSE'}
        if result.get('countryCode')!=country or re.sub(r'\s','',str(result.get('vatNumber',''))).upper()!=vat:
            return {'state':'unavailable','error_code':'MISMATCHED_PROVIDER_RESPONSE'}
        return {'state':'valid' if result['valid'] else 'invalid','business_name':supplied(result.get('name'),250),
            'address':supplied(result.get('address')),'city':supplied(result.get('traderCity'),100),'postal_code':supplied(result.get('traderPostalCode'),30),
            'provider_request_date':supplied(result.get('requestDate'),80),'request_identifier':supplied(result.get('requestIdentifier'),160),'error_code':None}
    except (httpx.HTTPError,ValueError,TypeError):
        return {'state':'unavailable','error_code':'TIMEOUT_OR_NETWORK'}

class Lookup(Input):
    country_code:str=Field(min_length=2,max_length=2)
    vat_number:str=Field(min_length=2,max_length=40)

@router.get('/onboarding-options',response_model=Result)
async def options(user=Depends(current_user)):
    await require(user,'customer.write')
    return {'countries':COUNTRIES,'vies_countries':VIES_COUNTRIES}

@router.post('/vies/lookup',response_model=Result)
async def lookup(body:Lookup,user=Depends(current_user)):
    await require(user,'customer.write')
    country,vat=normalize_vat(body.country_code,body.vat_number)
    await rate_limit('vies-user:'+user['id'],8,300)
    # Single-worker serial calls and a short server cache respect VIES concurrency limits.
    async with _lock:
        cached=await db.vies_checks.find_one({'actor_id':user['id'],'country_code':country,'vat_number':vat,'expires_at':{'$gt':now()}},{'_id':0},sort=[('created_at',-1)])
        if cached:return {**cached,'cached':True}
        result=await check_provider(country,vat)
        checked=now();hours=24 if result['state'] in ('valid','invalid') else 0
        expiry=(datetime.now(timezone.utc)+(timedelta(hours=hours) if hours else timedelta(seconds=45))).isoformat()
        row=document(actor_id=user['id'],country_code=country,crm_country_code='GR' if country=='EL' else 'GB' if country=='XI' else country,
            vat_number=vat,full_vat_number=country+vat,checked_at=checked,expires_at=expiry,provider='EC_VIES',environment='production',**result)
        await db.vies_checks.insert_one(row.copy())
    await audit(user,'crm.vies_checked','vies_check',row['id'],after={'country':country,'outcome':result['state']})
    return {**row,'cached':False}

async def evidence_for_save(user,lookup_id,country,vat,method):
    if not lookup_id:
        if method=='vies':fail(422,'VIES_CHECK_REQUIRED','Look up the VAT number and review its result before saving.')
        return {'state':'unverified','source':'manual'}
    check=await db.vies_checks.find_one({'id':lookup_id,'actor_id':user['id'],'environment':'production'},{'_id':0})
    if not check:fail(404,'VIES_CHECK_NOT_FOUND','This VIES lookup is unavailable. Run a new lookup.')
    normalized=re.sub(r'[\s.\-/]','',vat).upper()
    if normalized!=check['full_vat_number'] or country!=check['crm_country_code']:
        fail(422,'VIES_DETAILS_CHANGED','The VAT number or country changed after lookup. Run a new lookup or clear VIES evidence and use manual entry.')
    if method=='vies' and (check['state']!='valid' or check['expires_at']<=now()):
        fail(409,'VIES_CHECK_NOT_VALID','Automatic entry requires a current valid result. Retry VIES or use explicitly unverified manual entry.')
    return {'state':'valid' if method=='vies' else 'unverified','source':method,'lookup_id':check['id'],
        'checked_at':check['checked_at'],'lookup_outcome':check['state'],'request_identifier':check.get('request_identifier',''),
        'returned_business_name':check.get('business_name',''),'returned_address':check.get('address',''),
        'country_code':check['country_code'],'vat_number':check['vat_number']}