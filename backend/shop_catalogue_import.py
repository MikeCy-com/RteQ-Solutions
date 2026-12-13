"""RTEQ Shop CSV intake: CS-Cart or normalized catalogue, draft-only and reviewable.

Imports never invent images, stock ledger balances, translation, tax status or vendor activation.
"""
import csv
import html
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, db, document, audit, now, fail, permissions
from shop_policy import action

router = APIRouter(prefix='/shop')
FIELDS={'sku','slug','name_en','name_el','brand_name','category_path','product_type','price_minor','price_eur',
        'list_price_minor','list_price_eur','currency','description_en','body_en','seo_title_en',
        'seo_description_en','meta_keywords_en','search_words_en','eligible_tool_skus','support_scope',
        'support_days','source','external_id','source_image_path','source_stock_quantity'}
SOURCE_FIELDS={
    'source_weight_kg','source_shipping_freight_eur','source_original_price_eur','source_status','source_language','source_product_code','source_thumbnail_path','source_tax_label','source_features',
    'source_options','source_secondary_categories','source_date_added','source_popularity',
    'source_downloadable','source_file_links','source_ship_downloadable','source_free_shipping',
    'source_pay_by_points','source_override_points','source_exchange_rate_override','notes'
}
TYPES={'physical','accessory','software','digital','update_license','support_license','subscription'}
SCOPE={'none','tool','customer','both'}

class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__();self.text=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('p','br','li','h2','h3','h4'):self.text.append('\n')
    def handle_data(self,data):self.text.append(data)

def plain(value):
    parser=_PlainText()
    parser.feed(value or '')
    return re.sub(r'\n\s*\n+','\n',html.unescape(''.join(parser.text))).strip()

def slugify(value):
    value=unicodedata.normalize('NFKD',str(value)).encode('ascii','ignore').decode().lower()
    return re.sub('-+','-',re.sub('[^a-z0-9]+','-',value)).strip('-')[:95]

def money(value,default=0):
    if value is None or str(value).strip()=='':return default
    try:
        decimal=Decimal(str(value).strip())
        if decimal<0 or not decimal.is_finite() or decimal.as_tuple().exponent<-2:
            raise InvalidOperation
        result=int(decimal*100)
        if result>100000000:raise InvalidOperation
        return result
    except (InvalidOperation,ValueError):
        raise ValueError('Invalid EUR amount.')

def minor(value):
    try:
        if not re.fullmatch('[0-9]{1,9}',str(value).strip()):raise ValueError
        return int(value)
    except (TypeError,ValueError):
        raise ValueError('Price must be a nonnegative number of EUR cents.')

def legacy_category(row):
    path=(row.get('Category') or '').replace('///',' > ')
    if path.startswith('Vehicle Diagnostics'):
        path='Diagnostic Tools'+path[len('Vehicle Diagnostics'):]
    if path.startswith('Power Solutions'):
        path='Battery Service > Power Solutions'+path[len('Power Solutions'):]
    return path

def legacy_rows(rows):
    """Converts legacy CS-Cart semicolon export to drafts, never conflating updates with tools."""
    result=[];by_signature={}
    for row in rows:
        external=(row.get('Product id') or '').strip()
        if not re.fullmatch('[0-9]{1,10}',external):raise ValueError('Legacy row has invalid source product ID.')
        name=(row.get('Product name') or '').strip()
        is_update=legacy_category(row)=='Software & Firmware'
        features=row.get('Features') or ''
        brand_match=re.search(r'Brand:\s*E\[([^\]]+)\]',features)
        if brand_match:
            brand=brand_match.group(1)
        elif name.casefold().startswith('autotuner'):
            brand='AutoTuner'
        elif name.casefold().startswith('flex'):
            brand='FLEX'
        elif name.casefold().startswith('smartsafe'):
            brand='SmartSafe'
        elif name.casefold().startswith(('rteq','rteq ')):
            brand='RTEQ'
        elif name.casefold().startswith(('phoenix','artidiag','artipad','t-ninja','artilink','tornado','topscan','jumpsurge','bt','tnj','v2200','top key')):
            brand='TOPDON'
        else:
            brand='Unspecified'
        model=slugify(row.get('SEO name') or name)
        record={
            'sku':'LEGACY-'+external,'name_en':name+(' — 1-Year Software Update' if is_update else ''),
            'name_el':'','slug':model+('-one-year-update' if is_update else ''),
            'product_type':'update_license' if is_update else 'physical',
            'brand_name':brand,'category_path':legacy_category(row),
            'price_minor':str(money(row.get('Price',''))),'list_price_minor':str(money(row.get('List price',''))),
            'currency':'EUR','description_en':plain(row.get('Short description','')),
            'body_en':plain(row.get('Description','')),'seo_title_en':row.get('Page title',''),
            'seo_description_en':row.get('Meta description',''),
            'meta_keywords_en':row.get('Meta keywords',''),'search_words_en':row.get('Search words',''),
            'source':'cs-cart','external_id':external,
            'source_image_path':(row.get('Detailed image') or '').split('#',1)[0],
            'source_stock_quantity':row.get('Quantity',''),
            'source_original_price_eur':row.get('Price',''),
            'source_status':row.get('Status',''),
            'source_language':row.get('Language',''),
            'source_product_code':row.get('Product code',''),
            'source_thumbnail_path':row.get('Thumbnail',''),
            'source_weight_kg':row.get('Weight',''),'source_shipping_freight_eur':row.get('Shipping freight',''),
            'source_tax_label':row.get('Taxes',''),'source_features':features,
            'source_options':row.get('Options',''),
            'source_secondary_categories':row.get('Secondary categories',''),
            'source_date_added':row.get('Date added',''),
            'source_popularity':row.get('Popularity',''),
            'source_downloadable':row.get('Downloadable',''),
            'source_file_links':row.get('Files',''),
            'source_ship_downloadable':row.get('Ship downloadable',''),
            'source_free_shipping':row.get('Free shipping',''),
            'source_pay_by_points':row.get('Pay by points',''),
            'source_override_points':row.get('Override points',''),
            'source_exchange_rate_override':row.get('Override exchange rate',''),
            'eligible_tool_skus':'','support_scope':'none','support_days':''
        }
        # Two source records can describe the same device in distinct categories.
        # Merge only exact name, price, brand, type signatures; retain all source IDs.
        signature=(name.casefold(),record['price_minor'],brand.casefold(),record['product_type'])
        if signature in by_signature and not is_update:
            existing=by_signature[signature]
            existing['category_path']+=' | '+record['category_path']
            existing['external_id']+='|'+external
        else:
            result.append(record);by_signature[signature]=record
    for rec in result:
        if rec['product_type']!='update_license':continue
        original=rec['name_en'].replace(' — 1-Year Software Update','')
        key=slugify(original).replace('-passenger-car','').replace('-software-activation','')
        if key.startswith('phoenix-smart-max'):key='phoenix-max'
        match=next((v for v in result if v['product_type']=='physical' and
                    (slugify(v['name_en'])==key or
                     slugify(v['name_en']).replace(' ','')==key.replace('-',''))),None)
        if match:rec['eligible_tool_skus']=match['sku']
    return result

def parse_rows(text):
    try:
        sample=text[:12000]
        try:dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
        except csv.Error:dialect=csv.excel
        rows=list(csv.DictReader(io.StringIO(text),dialect=dialect))
    except (UnicodeError,csv.Error) as exc:raise ValueError('Invalid UTF-8 CSV file.') from exc
    if not rows or len(rows)>150:raise ValueError('Import between 1 and 150 records per batch.')
    if 'Product id' in rows[0] and 'Product name' in rows[0]:
        return legacy_rows(rows),'cs-cart'
    if not {'sku','name_en','product_type'}.issubset(rows[0]) or not ({'price_eur','price_minor'} & set(rows[0])):
        raise ValueError('Use the RTEQ normalized CSV with price_eur, or a supported CS-Cart product export.')
    return rows,'normalized'

def classify(row):
    sku=(row.get('sku') or '').strip().upper()
    slug=(row.get('slug') or slugify(row.get('name_en') or '')).strip().lower()
    if not re.fullmatch('[A-Z0-9][A-Z0-9._-]{1,79}',sku):raise ValueError('Invalid SKU.')
    if not re.fullmatch('[a-z0-9][a-z0-9-]{0,99}',slug):raise ValueError('Invalid product slug.')
    typ=(row.get('product_type') or 'physical').strip()
    if typ not in TYPES:raise ValueError('Unsupported product type.')
    def import_amount(euro_key, minor_key):
        euro_value=str(row.get(euro_key) or '').strip()
        minor_value=str(row.get(minor_key) or '').strip()
        if euro_value and minor_value:
            raise ValueError(f'Provide {euro_key} only; do not combine EUR and legacy minor-unit columns.')
        return money(euro_value) if euro_value else minor(minor_value or '0')
    price=import_amount('price_eur','price_minor')
    list_price=import_amount('list_price_eur','list_price_minor')
    scope=(row.get('support_scope') or 'none').strip()
    if scope not in SCOPE:raise ValueError('Choose a valid support scope.')
    if typ=='support_license' and scope=='none':
        raise ValueError('Support licence must cover a tool, customer, or both.')
    if typ!='support_license' and scope!='none':
        raise ValueError('Support scope is only for a support-licence product.')
    duration=int(row.get('support_days') or 365)
    if not 1<=duration<=3650:raise ValueError('Support duration must be 1–3650 days.')
    name=(row.get('name_en') or '').strip()
    if not name or len(name)>250:raise ValueError('Product needs an English name.')
    if row.get('currency','EUR').strip() not in ('','EUR'):raise ValueError('Only EUR catalogue imports are supported.')
    meta={k:str(row.get(k) or '') for k in ['source','external_id','source_image_path',
         'source_stock_quantity',*sorted(SOURCE_FIELDS)] if row.get(k)}
    if len(str(meta))>11500:raise ValueError('Import source metadata exceeds 11.5 kB.')
    eligible=[sku.strip().upper() for sku in (row.get('eligible_tool_skus') or '').split('|') if sku.strip()]
    if len(eligible)!=len(set(eligible)) or len(eligible)>100:
        raise ValueError('License tool SKU references must be unique.')
    categories=[p.strip() for p in (row.get('category_path') or '').split('|') if p.strip()]
    if not categories:raise ValueError('Choose at least one category path.')
    for path in categories:
        parts=[seg.strip() for seg in path.split('>')]
        if not 1<=len(parts)<=4 or any(not p or len(p)>100 for p in parts):
            raise ValueError('Category paths must have 1–4 nonempty levels.')
    return {
        'sku':sku,'slug':slug,'name_en':name,'name_el':(row.get('name_el') or '').strip(),
        'brand_name':(row.get('brand_name') or 'RTEQ').strip()[:100],
        'category_paths':categories,'product_type':typ,'price_minor':price,
        'list_price_minor':list_price,
        'description_en':(row.get('description_en') or '').strip(),
        'body_en':(row.get('body_en') or '').strip(),
        'seo_title_en':(row.get('seo_title_en') or '').strip(),
        'seo_description_en':(row.get('seo_description_en') or '').strip(),
        'meta_keywords_en':(row.get('meta_keywords_en') or '').strip(),
        'search_words_en':(row.get('search_words_en') or '').strip(),
        'source_metadata':meta,'eligible_tool_skus':eligible,
        'support_scope':scope,'support_days':duration
    }

@router.post('/import/catalogue/preview',response_model=Result)
async def preview(file:UploadFile=File(...),user=Depends(current_user)):
    await action(user,'shop.products.create')
    await action(user,'shop.products.edit')
    await action(user,'shop.pricing.edit')
    await action(user,'shop.products.publish')  # Active brand records need authorized publication.
    await action(user,'shop.licenses.assign')
    raw=await file.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:fail(422,'IMPORT_TOO_LARGE','CSV must be smaller than 2 MB.')
    try:
        rows,source=parse_rows(raw.decode('utf-8-sig'))
    except (UnicodeError,ValueError) as exc:
        fail(422,'INVALID_CATALOGUE_CSV',str(exc)[:280])
    candidates=[];errors=[];seen_skus=set();seen_slugs=set()
    for index,row in enumerate(rows,2):
        try:
            parsed=classify(row)
            if parsed['sku'] in seen_skus or parsed['slug'] in seen_slugs:
                raise ValueError('Duplicate SKU or slug within this import.')
            seen_skus.add(parsed['sku']);seen_slugs.add(parsed['slug'])
            current=await db.products.find_one({'$or':[{'sku':parsed['sku']},{'slug':parsed['slug']}]},
                                               {'_id':0,'id':1,'sku':1,'slug':1,'revision':1,'source_metadata':1})
            if current and (current.get('sku')!=parsed['sku'] or current.get('slug')!=parsed['slug']):
                raise ValueError('SKU or slug belongs to an existing different product; review manually.')
            if current and current.get('source_metadata',{}).get('source') not in (parsed['source_metadata'].get('source'),):
                raise ValueError('Existing product was not imported from this source; use the product editor to reconcile.')
            candidates.append({**parsed,'operation':'update' if current else 'create',
                               'existing_id':current['id'] if current else None,
                               'revision':current['revision'] if current else None})
        except (ValueError,TypeError) as exc:
            errors.append({'row':index,'message':str(exc)[:280]})
    batch=document(created_by=user['id'],rows=candidates,errors=errors,status='preview',
                   source=source,uploaded_at=now())
    await db.shop_imports.insert_one(batch.copy())
    return {'id':batch['id'],'valid_count':len(candidates),'errors':errors,'source':source,
            'create_count':sum(item['operation']=='create' for item in candidates),
            'update_count':sum(item['operation']=='update' for item in candidates),
            'preview':[{'sku':r['sku'],'title':{'en':r['name_en'],'el':r['name_el']},
                        'price_minor':r['price_minor'],'product_type':r['product_type'],
                        'operation':r['operation']} for r in candidates]}

async def ensure_brand(name,user):
    from shop_taxonomy import save
    row=await db.brands.find_one({'title.en':{'$regex':'^'+re.escape(name)+'$','$options':'i'},
                                  'status':{'$ne':'archived'}},{'_id':0,'id':1})
    if row:return row['id']
    name_slug=slugify(name)
    if not name_slug:fail(422,'IMPORT_BRAND','Valid brand name required.')
    existing=await db.brands.find_one({'slug':name_slug},{'_id':0,'id':1})
    if existing:fail(409,'IMPORT_BRAND_CONFLICT','An archived or differently named brand already uses the slug.')
    row=await save('brands',{'title':{'en':name,'el':''},'slug':name_slug},user)
    return row['id']

async def ensure_category(path,user):
    from shop_taxonomy import save
    parent=None;slugs=[]
    for part in (p.strip() for p in path.split('>')):
        slugs.append(slugify(part))
        row=await db.product_categories.find_one({
            'title.en':{'$regex':'^'+re.escape(part)+'$','$options':'i'},
            'parent_id':parent,'status':{'$ne':'archived'}},{'_id':0,'id':1})
        if not row:
            full_slug='-'.join(slugs)[:95]
            collision=await db.product_categories.find_one({'slug':full_slug},{'_id':0,'id':1})
            if collision:
                full_slug='-'.join(slugs)[-82:]+'-'+str(len(slugs))
                if await db.product_categories.find_one({'slug':full_slug},{'_id':0,'id':1}):
                    fail(409,'CATEGORY_COLLISION','Category slug collision requires manual reconciliation.')
            row=await save('categories',{'title':{'en':part,'el':''},
                'slug':full_slug,'parent_id':parent},user)
        parent=row['id']
    return parent

def make_product(row,existing=None):
    from shop_catalog import Product
    baseline=existing or {}
    en=row['name_en']
    title={**baseline.get('title',{}),'en':en}
    if row['name_el']:title['el']=row['name_el']
    fields={'title':title,'slug':row['slug'],'sku':row['sku'],
        'product_type':row['product_type'],
        'description':{**baseline.get('description',{}),'en':row['description_en']},
        'body':{**baseline.get('body',{}),'en':row['body_en']},
        'seo_title':{**baseline.get('seo_title',{}),'en':row['seo_title_en']},
        'seo_description':{**baseline.get('seo_description',{}),'en':row['seo_description_en']},
        'meta_keywords':{**baseline.get('meta_keywords',{}),'en':row['meta_keywords_en']},
        'search_words':{**baseline.get('search_words',{}),'en':row['search_words_en']},
        'price_minor':row['price_minor'],'list_price_minor':row['list_price_minor'],
        'free_shipping':row['source_metadata'].get('source_free_shipping','').strip().upper()=='Y',
        'shipping_freight_minor':money(row['source_metadata'].get('source_shipping_freight_eur','')),
        'popularity':int(row['source_metadata'].get('source_popularity') or 0),
        'support_scope':row['support_scope'],'support_duration_days':row['support_days'],
        'source_metadata':{**baseline.get('source_metadata',{}),**row['source_metadata']},
        'currency':'EUR','purchase_mode':'enquiry','fulfilment_mode':'license' if row['product_type'] in ('update_license','support_license') else 'manual',
        'revision':baseline.get('revision',1)}
    if row['product_type']=='physical':
        weight=row['source_metadata'].get('source_weight_kg','')
        if weight:
            try:fields['weight_g']=int(Decimal(weight)*1000)
            except (InvalidOperation,ValueError):pass
    merged={**baseline,**fields}
    return Product(**{key:value for key,value in merged.items() if key in Product.model_fields})

async def link_license(row,product,user):
    """Create a manual-activation entitlement definition; product is never auto-published."""
    from shop_taxonomy import save
    from shop_catalog import Product,update_product
    if row['product_type'] not in ('update_license','support_license'):return {'status':'not_license'}
    target_ids=[]
    for sku in row['eligible_tool_skus']:
        tool=await db.products.find_one({'sku':sku,'product_type':{'$in':['physical','accessory','software']}},
                                        {'_id':0,'id':1})
        if tool:target_ids.append(tool['id'])
    kind='updates' if row['product_type']=='update_license' else 'support'
    scope=row['support_scope']
    definition_slug=('import-'+slugify(row['sku']))[:99]
    definition=await db.license_definitions.find_one({'slug':definition_slug},{'_id':0})
    desired={'title':{'en':row['name_en'],'el':row['name_el']},
             'slug':definition_slug,'entitlement_kind':kind,
             'duration_days':row['support_days'] if kind=='support' else 365,
             'requires_tool':kind=='updates' or scope in ('tool','both'),
             'support_scope':scope if kind=='support' else 'none',
             'eligible_product_ids':target_ids,'activation_workflow':'manual',
             'renewal_behavior':'manual','categories':['technical'] if kind=='support' else []}
    if definition:
        desired['revision']=definition['revision']
        definition=await save('license-definitions',desired,user,definition['id'])
    else:definition=await save('license-definitions',desired,user)
    old=await db.products.find_one({'id':product['id']},{'_id':0})
    if not old:fail(409,'IMPORT_PRODUCT_MISSING','License product was removed.')
    updated={**old,'license_definition_ids':[definition['id']],
             'eligible_tool_ids':target_ids,'revision':old['revision']}
    payload=Product(**{key:value for key,value in updated.items() if key in Product.model_fields})
    await update_product(product['id'],payload,user)
    return {'status':'linked' if target_ids or scope=='customer' else 'target_review',
            'eligible_tool_ids':target_ids}

@router.post('/import/catalogue/{id}/commit',response_model=Result)
async def commit(id:str,user=Depends(current_user)):
    await action(user,'shop.products.create')
    await action(user,'shop.products.edit')
    await action(user,'shop.pricing.edit')
    await action(user,'shop.products.publish')
    await action(user,'shop.licenses.assign')
    batch=await db.shop_imports.find_one({'id':id,'created_by':user['id']},{'_id':0})
    if not batch:fail(404,'NOT_FOUND','Import preview not found.')
    if batch['errors']:fail(422,'IMPORT_HAS_ERRORS','Fix all import errors before committing.')
    if batch['status']!='preview':fail(409,'IMPORT_ALREADY_HANDLED','This batch is already processing.')
    claimed=await db.shop_imports.update_one({'id':id,'status':'preview'},{'$set':{'status':'processing'}})
    if not claimed.modified_count:fail(409,'IMPORT_ALREADY_HANDLED','Import already in progress.')
    from shop_catalog import Product,create_product,update_product
    results=[];licenses=[]
    # First load physical tools, then license products, finally attach tool-bound definitions.
    ordered=sorted(batch['rows'],key=lambda row:row['product_type'] in ('update_license','support_license'))
    for row in ordered:
        try:
            brand_id=await ensure_brand(row['brand_name'],user)
            category_ids=[await ensure_category(path,user) for path in row['category_paths']]
            old=await db.products.find_one({'sku':row['sku']},{'_id':0})
            if row['operation']=='update':
                if not old or old['id']!=row['existing_id'] or old['revision']!=row['revision']:
                    fail(409,'IMPORT_STALE_RECORD','A product changed after import preview.')
            elif old:fail(409,'IMPORT_SKU_CONFLICT','Another product now uses this SKU.')
            product_data=make_product(row,old)
            product_data=Product(**{**product_data.model_dump(),'brand_id':brand_id,
                                   'category_ids':list(dict.fromkeys(category_ids))})
            saved=(await update_product(old['id'],product_data,user)) if old else (await create_product(product_data,user))
            results.append({'sku':row['sku'],'id':saved['id'],'operation':row['operation'],'ok':True})
            if row['product_type'] in ('update_license','support_license'):licenses.append((row,saved))
        except Exception as exc:
            from fastapi import HTTPException
            if isinstance(exc,HTTPException):
                message=exc.detail.get('message',str(exc.detail)) if isinstance(exc.detail,dict) else str(exc.detail)
            elif isinstance(exc,DuplicateKeyError):message='Duplicate SKU or catalogue index.'
            else:message='Import row requires manual correction.'
            results.append({'sku':row['sku'],'ok':False,'error':str(message)[:250]})
    for row,product in licenses:
        try:
            result=await link_license(row,product,user)
            for entry in results:
                if entry['sku']==row['sku'] and entry['ok']:entry['license_link']=result
        except Exception:
            for entry in results:
                if entry['sku']==row['sku'] and entry['ok']:
                    entry['license_link']={'status':'target_review'}
    await db.shop_imports.update_one({'id':id},{'$set':{'status':'completed','results':results,
        'completed_at':now()}})
    await audit(user,'shop.catalogue_csv_imported','shop_import',id,after={
        'created_or_updated':sum(bool(x.get('ok')) for x in results),
        'failed':sum(not x.get('ok') for x in results)})
    return {'results':results,'requires_publication_review':True,
            'license_target_review_count':sum(x.get('license_link',{}).get('status')=='target_review'
                                              for x in results)}
