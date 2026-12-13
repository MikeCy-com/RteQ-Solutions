"""Single authoritative catalogue in existing products/brands; no CMS commerce writer."""
import csv,io,json,re,copy
from collections import Counter
from typing import Literal
from fastapi import APIRouter,Depends,Query,Response,UploadFile,File
from pydantic import Field,model_validator
from pymongo.errors import DuplicateKeyError
from core import db,Input,Result,document,now,uid,fail,audit,event,permissions,require
from auth import current_user
from editorial import safe_url
from shop_policy import action,product_projection

router=APIRouter(prefix='/shop')
TYPES=['physical','software','digital','update_license','support_license','subscription','accessory','bundle','service','unclassified']

class BundleComponent(Input):
    product_id:str=Field(min_length=1,max_length=100)
    variant_id:str|None=None
    quantity:int=Field(default=1,ge=1,le=99)

class Variant(Input):
    id:str|None=None
    sku:str=Field(min_length=2,max_length=80)
    barcode:str=Field(default='',max_length=100)
    barcodes:list[str]=Field(default_factory=list,max_length=20)
    manufacturer_part_number:str=Field(default='',max_length=100)
    name:dict=Field(default_factory=dict)
    attributes:dict[str,str]=Field(default_factory=dict)
    price_minor:int=Field(ge=0,le=100000000)
    cost_price_minor:int|None=Field(default=None,ge=0,le=100000000)
    stock_tracking:bool=False
    low_stock_threshold:int=Field(default=2,ge=0,le=1000000)
    status:Literal['active','archived']='active'

class Product(Input):
    title:dict
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    sku:str=Field(min_length=2,max_length=80)
    barcode:str=Field(default='',max_length=100)
    barcodes:list[str]=Field(default_factory=list,max_length=20)
    manufacturer_part_number:str=Field(default='',max_length=100)
    product_type:Literal['physical','software','digital','update_license','support_license','subscription','accessory','bundle','service','unclassified']='physical'
    requires_tool_registration:bool=True
    brand_id:str|None=None
    category_ids:list[str]=Field(default_factory=list,max_length=20)
    description:dict=Field(default_factory=dict)
    body:dict=Field(default_factory=dict)
    image:str=''
    gallery:list[str]=Field(default_factory=list,max_length=15)
    alt:dict=Field(default_factory=dict)
    sections:list[dict]=Field(default_factory=list,max_length=20)
    specifications:list[dict]=Field(default_factory=list,max_length=50)
    package_contents:dict=Field(default_factory=dict)
    list_price_minor:int=Field(default=0,ge=0,le=100000000)
    shipping_freight_minor:int=Field(default=0,ge=0,le=100000000)
    free_shipping:bool=False
    popularity:int=Field(default=0,ge=0,le=100000000)
    meta_keywords:dict=Field(default_factory=dict)
    search_words:dict=Field(default_factory=dict)
    source_metadata:dict=Field(default_factory=dict)
    support_scope:Literal['none','tool','customer','both']='none'
    support_duration_days:int=Field(default=365,ge=1,le=3650)
    eligible_tool_ids:list[str]=Field(default_factory=list,max_length=100)
    price_minor:int=Field(default=0,ge=0,le=100000000)
    cost_price_minor:int|None=Field(default=None,ge=0,le=100000000)
    currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    tax_category_id:str|None=None
    price_includes_tax:bool=False
    purchase_mode:Literal['enquiry','purchase']='enquiry'
    stock_tracking:bool=False
    low_stock_threshold:int=Field(default=2,ge=0,le=1000000)
    weight_g:int|None=Field(default=None,ge=0,le=100000000)
    dimensions_mm:dict=Field(default_factory=dict)
    warranty_terms:dict=Field(default_factory=dict)
    channels:list[Literal['website','dealer','staff']]=Field(default_factory=lambda:['website','dealer','staff'])
    featured:bool=False
    related_ids:list[str]=Field(default_factory=list,max_length=30)
    cross_sell_ids:list[str]=Field(default_factory=list,max_length=30)
    upsell_ids:list[str]=Field(default_factory=list,max_length=30)
    bundle_components:list[BundleComponent]=Field(default_factory=list,max_length=30)
    variants:list[Variant]=Field(default_factory=list,max_length=50)
    license_definition_ids:list[str]=Field(default_factory=list,max_length=10)
    fulfilment_mode:Literal['shipping','manual','digital','license']='manual'
    internal_supplier_notes:str=Field(default='',max_length=2000)
    seo_title:dict=Field(default_factory=dict)
    seo_description:dict=Field(default_factory=dict)
    noindex:bool=False
    revision:int=Field(default=1,ge=1)
    @model_validator(mode='after')
    def product_types(self):
        if self.product_type not in ('physical','accessory') and (self.stock_tracking or self.weight_g or any(v.stock_tracking for v in self.variants)):
            raise ValueError('Physical stock and shipping fields are not valid for this product type.')
        if self.product_type!='bundle' and self.bundle_components:
            raise ValueError('Bundle components are only valid for bundle products.')
        if self.product_type not in ('support_license','bundle') and self.support_scope!='none':
            raise ValueError('Support scope applies only to support products and bundles.')
        if self.product_type not in ('support_license','update_license','subscription','bundle','accessory') and self.eligible_tool_ids:
            raise ValueError('Only licences, subscriptions, bundles or accessories can target tools.')
        if self.product_type!='support_license' and self.support_duration_days!=365:
            raise ValueError('Support term applies only to a support license.')
        component_ids=[component.product_id for component in self.bundle_components]
        if len(component_ids)!=len(set(component_ids)):
            raise ValueError('A product may appear only once in a bundle.')
        return self

def _public_bundle_component(component,product_snapshot):
    """Build a deliberately small public snapshot for one published bundle item."""
    result={
        'product_id':product_snapshot.get('id'),
        'title':product_snapshot.get('title',{}),
        'slug':product_snapshot.get('slug',''),
        'path':'/products/'+product_snapshot.get('slug',''),
        'image':product_snapshot.get('image',''),
        'sku':product_snapshot.get('sku',''),
        'quantity':component.get('quantity',1),
    }
    variant_id=component.get('variant_id')
    if variant_id:
        variant=next((item for item in product_snapshot.get('variants',[]) if item.get('id')==variant_id and item.get('status','active')=='active'),None)
        if not variant:fail(422,'BUNDLE_VARIANT_REQUIRED','Choose an active variant for every bundle component.')
        result.update(variant_id=variant['id'],variant_name=variant.get('name',{}),variant_sku=variant.get('sku',''),variant_attributes=variant.get('attributes',{}))
    return result

def normalize_barcode(value):
    return str(value or '').strip().casefold()


def _products_query(q='',status='',product_type='',brand_id='',category_id='',channel='',currency='',price_min_minor=None,price_max_minor=None):
    clauses=[]
    if q:
        term={'$regex':re.escape(q[:100]),'$options':'i'}
        clauses.append({'$or':[
            {'title.en':term},{'title.el':term},{'sku':term},{'variants.sku':term},
            {'barcode':term},{'barcodes':term},{'variants.barcode':term},{'variants.barcodes':term},
            {'manufacturer_part_number':term},{'variants.manufacturer_part_number':term},
        ]})
    if status:clauses.append({'status':status})
    if product_type:clauses.append({'product_type':product_type})
    if brand_id:clauses.append({'brand_id':brand_id})
    if category_id:clauses.append({'category_ids':category_id})
    if channel:clauses.append({'channels':channel})
    if currency:clauses.append({'currency':currency})
    if price_min_minor is not None or price_max_minor is not None:
        if not currency:fail(422,'PRICE_CURRENCY_REQUIRED','Choose a currency when filtering by price.')
        if price_min_minor is not None and price_max_minor is not None and price_min_minor>price_max_minor:
            fail(422,'INVALID_PRICE_RANGE','Minimum price must not exceed maximum price.')
        price_filter={}
        if price_min_minor is not None:price_filter['$gte']=price_min_minor
        if price_max_minor is not None:price_filter['$lte']=price_max_minor
        clauses.append({'$or':[
            {'price_minor':price_filter},
            {'variants':{'$elemMatch':{'price_minor':price_filter,'status':{'$ne':'archived'}}}},
        ]})
    return {'$and':clauses} if clauses else {}

def duplicate_key_failure(error):
    details=getattr(error,'details',{}) or {}
    pattern=details.get('keyPattern',{})
    message=str(error)
    if 'barcode_keys' in pattern or 'barcode_keys' in message:
        fail(409,'DUPLICATE_BARCODE','Another product or variant already uses this barcode.')
    if 'slug' in pattern or 'slug' in message:
        fail(409,'DUPLICATE_SLUG','Another product already uses this URL slug.')
    fail(409,'DUPLICATE_SKU','A product or variant already uses this SKU.')

def _record_barcodes(product):
    values=[]
    for raw in [product.get('barcode',''),*product.get('barcodes',[])]:
        value=normalize_barcode(raw)
        if value and value not in values:values.append(value)
    for variant in product.get('variants',[]):
        if variant.get('status','active')=='archived':continue
        for raw in [variant.get('barcode',''),*variant.get('barcodes',[])]:
            value=normalize_barcode(raw)
            if value and value not in values:values.append(value)
    return values

def _record_barcode_assignments(product):
    values=[]
    for owner in [product,*[v for v in product.get('variants',[]) if v.get('status','active')!='archived']]:
        seen=set()
        for raw in [owner.get('barcode',''),*owner.get('barcodes',[])]:
            value=normalize_barcode(raw)
            if value and value not in seen:values.append(value);seen.add(value)
    return values

def localized_validate(data,publish=False):
    from editorial import validate_page_sections
    validate_page_sections(data.get('sections',[]),publish)
    if not any(data.get('title',{}).get(lang,'').strip() for lang in ('en','el')):fail(422,'TITLE_REQUIRED','Enter a product name.')
    for key in ('title','description','body','alt','seo_title','seo_description','warranty_terms','package_contents','meta_keywords','search_words'):
        value=data.get(key,{})
        if not isinstance(value,dict) or set(value)-{'en','el'} or any(not isinstance(x,str) or len(x)>20000 for x in value.values()):fail(422,'INVALID_TRANSLATION','Use English/Greek text fields.')
    if publish:
        for lang in ('en','el'):
            if not data['title'].get(lang) or not (data['description'].get(lang) or data['body'].get(lang)):fail(422,'TRANSLATIONS_REQUIRED','Complete English and Greek product content before publication.')
            if data.get('image') and not data['alt'].get(lang):fail(422,'ALT_REQUIRED','Add image descriptions in both languages.')

async def prepare(data,user,old=None):
    localized_validate(data)
    config=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'currency':1})
    if data['currency']!=config['currency']:fail(422,'UNSUPPORTED_CURRENCY','Only the configured Shop currency is enabled.')
    if 'shop.cost.view' not in permissions(user):
        if data.get('cost_price_minor') is not None or data.get('internal_supplier_notes'):await action(user,'shop.cost.view')
        data['cost_price_minor']=(old or {}).get('cost_price_minor');data['internal_supplier_notes']=(old or {}).get('internal_supplier_notes','')
    # Main photo is separate from ordered secondary gallery; prevent duplicates.
    image=data.get('image','')
    gallery=data.get('gallery',[])
    if len(gallery)!=len(set(gallery)) or (image and image in gallery):
        fail(422,'DUPLICATE_IMAGE','Choose a main image once and keep gallery images unique.')
    for value in [image]+gallery:safe_url(value)
    # A saved specification owns its bilingual label and optional preset value.
    resolved=[]
    for original in data.get('specifications',[]):
        definition_id=original.get('specification_id')
        if definition_id:
            definition=await db.product_specifications.find_one({'id':definition_id,'status':'active'},{'_id':0})
            if not definition:
                fail(422,'SPEC_NOT_FOUND','Select an active saved specification.')
            entry={'specification_id':definition_id,'label':definition['title']['en'],
                   'label_translations':definition['title'], 'value':'', 'value_translations':{'en':'','el':''}}
            preset_id=original.get('preset_value_id')
            if preset_id:
                preset=next((v for v in definition.get('values',[]) if v['id']==preset_id),None)
                if not preset:fail(422,'SPEC_OPTION_NOT_FOUND','Select an existing preset value.')
                entry.update(preset_value_id=preset_id,value=preset['title']['en'],value_translations=preset['title'])
            else:
                supplied=original.get('value_translations') or {}
                if not isinstance(supplied,dict) or any(not isinstance(supplied.get(lang),str) or len(supplied.get(lang))>500 for lang in ('en','el')):
                    fail(422,'SPEC_VALUE','Enter a custom specification value in both languages.')
                entry['value_translations']={lang:supplied[lang].strip() for lang in ('en','el')}
                entry['value']=entry['value_translations']['en']
        else:
            label=original.get('label','')
            value=original.get('value','')
            if not isinstance(label,str) or not isinstance(value,str) or not 1<=len(label.strip())<=200 or len(value)>500:
                fail(422,'SPEC_VALUE','Enter a valid specification name and value.')
            entry={'label':label.strip(),'value':value.strip()}
        resolved.append(entry)
    data['specifications']=resolved
    if data['brand_id'] and not await db.brands.find_one({'id':data['brand_id'],'status':{'$ne':'archived'}},{'_id':0,'id':1}):fail(422,'BRAND_NOT_FOUND','Select an active saved brand.')
    for id in data['category_ids']:
        if not await db.product_categories.find_one({'id':id,'status':{'$ne':'archived'}},{'_id':0,'id':1}):fail(422,'CATEGORY_NOT_FOUND','Select valid product categories.')
    for id in set(data['related_ids']+data['cross_sell_ids']+data['upsell_ids']):
        if old and id==old['id']:fail(422,'SELF_REFERENCE','A product cannot reference itself as a related product.')
        if not await db.products.find_one({'id':id},{'_id':0,'id':1}):fail(422,'PRODUCT_NOT_FOUND','A related product was not found.')
    if data['product_type']=='support_license' and data.get('support_scope')=='none':
        fail(422,'SUPPORT_SCOPE_REQUIRED','Choose tool, customer, or both support coverage.')
    if data['product_type']=='bundle':
        if data.get('purchase_mode')!='enquiry':fail(422,'BUNDLE_CHECKOUT_GATED','Bundles remain enquiry-only until component pricing, stock reservation and fulfilment are implemented.')
        support_types=[]
        for component in data.get('bundle_components',[]):
            if old and component['product_id']==old['id']:fail(422,'SELF_REFERENCE','A bundle cannot contain itself.')
            source=await db.products.find_one({'id':component['product_id']},{'_id':0,'id':1,'product_type':1,'support_scope':1,'variants':1})
            if not source:fail(422,'BUNDLE_COMPONENT_NOT_FOUND','A bundle component was not found.')
            if source.get('product_type')=='bundle':fail(422,'NESTED_BUNDLE','Nested bundles are not supported.')
            if source.get('product_type')=='support_license':support_types.append(source.get('support_scope','none'))
            if component.get('variant_id') and not any(v.get('id')==component['variant_id'] and v.get('status','active')=='active' for v in source.get('variants',[])):
                fail(422,'BUNDLE_VARIANT_REQUIRED','Choose an active variant for every bundle component.')
        scope=data.get('support_scope','none')
        covered=set()
        for entry in support_types:
            if entry in ('tool','both'):covered.add('tool')
            if entry in ('customer','both'):covered.add('customer')
        if scope=='tool' and 'tool' not in covered:fail(422,'BUNDLE_SUPPORT_COMPONENT','Add tool support coverage to the bundle.')
        if scope=='customer' and 'customer' not in covered:fail(422,'BUNDLE_SUPPORT_COMPONENT','Add customer support coverage to the bundle.')
        if scope=='both' and covered!={'tool','customer'}:fail(422,'BUNDLE_SUPPORT_COMPONENT','Add both tool and customer support coverage.')
    elif data.get('bundle_components'):
        fail(422,'BUNDLE_TYPE_REQUIRED','Bundle components can only be added to a bundle product.')
    if len(set(data.get('eligible_tool_ids',[])))!=len(data.get('eligible_tool_ids',[])):
        fail(422,'DUPLICATE_LICENSE_TARGET','Select each eligible tool only once.')
    if old and old['id'] in data.get('eligible_tool_ids',[]):
        fail(422,'SELF_REFERENCE','An accessory cannot be its own compatible tool.')
    for tool_id in data.get('eligible_tool_ids',[]):
        tool=await db.products.find_one({'id':tool_id,'product_type':{'$in':['physical','accessory','software']},'status':{'$nin':['archived','discontinued']}},{'_id':0,'id':1})
        if not tool:fail(422,'INVALID_LICENSE_TARGET','Select an active compatible tool product.')
    if data.get('source_metadata'):
        from cms import validate_text_tree
        validate_text_tree(data['source_metadata'])
        if len(str(data['source_metadata']))>12000:
            fail(422,'SOURCE_METADATA_LIMIT','Imported source information exceeds its size limit.')
    for id in data['license_definition_ids']:
        definition=await db.license_definitions.find_one({'id':id},{'_id':0,'id':1,'requires_tool':1,'eligible_product_ids':1})
        if not definition:fail(422,'LICENSE_DEFINITION_REQUIRED','Select an existing license definition.')
        if data.get('eligible_tool_ids') and definition.get('requires_tool') and not set(data['eligible_tool_ids']).issubset(set(definition.get('eligible_product_ids',[]))):
            fail(422,'LICENSE_TARGET_MISMATCH','The license definition must permit the selected tools.')
    sensitive_price=['price_minor','currency','price_includes_tax','tax_category_id','purchase_mode']
    if any(data.get(k)!=(old or {}).get(k) for k in sensitive_price):
        # An unpriced enquiry draft is allowed for catalog-only staff.
        if old or data.get('price_minor'):await action(user,'shop.pricing.edit')
    if data.get('cost_price_minor')!=(old or {}).get('cost_price_minor') or data.get('internal_supplier_notes')!=(old or {}).get('internal_supplier_notes',''):
        await action(user,'shop.cost.view')
    if data.get('stock_tracking')!=(old or {}).get('stock_tracking',False):await action(user,'shop.inventory.adjust')
    if old and old.get('product_type') not in (None,'unclassified',data['product_type']):
        if await db.checkout_orders.find_one({'items.product_id':old['id']},{'_id':0,'id':1}):fail(409,'HISTORICAL_PRODUCT_TYPE','Create a new product rather than changing the type of an already ordered item.')
    existing={v['id']:v for v in (old or {}).get('variants',[]) if v.get('id')};variants=[];sku_keys=[]
    def clean_codes(record):
        codes=[];seen=set()
        for raw in [record.get('barcode',''),*record.get('barcodes',[])]:
            value=str(raw or '').strip();key=normalize_barcode(value)
            if key and key not in seen:codes.append(value);seen.add(key)
        record['barcodes']=codes;record['barcode']=codes[0] if codes else ''
    clean_codes(data)
    data['manufacturer_part_number']=str(data.get('manufacturer_part_number','') or '').strip()
    def sku(value):
        value=value.strip().upper()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]{1,79}',value):fail(422,'INVALID_SKU','Use a 2–80 character SKU with letters, digits, dots, hyphens or underscores.')
        return value
    data['sku']=sku(data['sku']);sku_keys.append(data['sku'])
    for v in data['variants']:
        if v.get('id') and v['id'] not in existing:fail(422,'VARIANT_NOT_FOUND','Variant does not belong to this product.')
        v['id']=v.get('id') or uid();v['sku']=sku(v['sku']);sku_keys.append(v['sku'])
        clean_codes(v);v['manufacturer_part_number']=str(v.get('manufacturer_part_number','') or '').strip()
        oldv=existing.get(v['id'],{})
        if 'shop.cost.view' not in permissions(user):
            if v.get('cost_price_minor') is not None:await action(user,'shop.cost.view')
            v['cost_price_minor']=oldv.get('cost_price_minor')
        if v['price_minor']!=oldv.get('price_minor') or v.get('cost_price_minor')!=oldv.get('cost_price_minor'):
            await action(user,'shop.pricing.edit')
            if v.get('cost_price_minor')!=oldv.get('cost_price_minor'):await action(user,'shop.cost.view')
        if v['stock_tracking']!=oldv.get('stock_tracking',False):await action(user,'shop.inventory.adjust')
        variants.append(v)
    if len(sku_keys)!=len(set(sku_keys)):fail(422,'DUPLICATE_SKU','Base and variant SKUs must be distinct.')
    for id,v in existing.items():
        if not any(x['id']==id for x in variants):
            if await db.checkout_orders.find_one({'items.variant_id':id},{'_id':0,'id':1}):variants.append({**v,'status':'archived'});sku_keys.append(v['sku'])
    duplicate=await db.products.find_one({'sku_keys':{'$in':sku_keys},'id':{'$ne':(old or {}).get('id')}},{'_id':0,'id':1})
    if duplicate:fail(409,'DUPLICATE_SKU','A product or variant already uses one of these SKUs.')
    data.update(variants=variants,sku_keys=sku_keys)
    proposed_codes=_record_barcodes(data)
    old_counts=Counter(_record_barcode_assignments(old or {}))
    assigned=[]
    for owner in [data,*[v for v in variants if v.get('status','active')!='archived']]:
        owner_codes=[]
        for raw in [owner.get('barcode',''),*owner.get('barcodes',[])]:
            key=normalize_barcode(raw)
            if key and key not in owner_codes:owner_codes.append(key)
        assigned.extend(owner_codes)
    proposed_counts=Counter(assigned)
    if any(count>old_counts.get(code,0) for code,count in proposed_counts.items() if count>1):
        fail(422,'DUPLICATE_BARCODE','A barcode cannot be assigned to more than one product or variant.')
    barcode_keys=[]
    legacy_conflicts=set()
    for code in proposed_codes:
        pattern={'$regex':'^'+re.escape(code)+'$','$options':'i'}
        clauses=[{'barcode':pattern},{'barcodes':pattern},{'barcode_keys':code},
                 {'variants':{'$elemMatch':{'status':{'$ne':'archived'},'$or':[{'barcode':pattern},{'barcodes':pattern}]}}}]
        collision=await db.products.find_one({'id':{'$ne':(old or {}).get('id')},'$or':clauses},{'_id':0,'id':1})
        if collision:
            if code not in old_counts:fail(409,'DUPLICATE_BARCODE','Another product or variant already uses this barcode.')
            legacy_conflicts.add(code)
        else:barcode_keys.append(code)
    data['barcode_keys']=[code for code in barcode_keys if code not in legacy_conflicts]
    if data['brand_id']:
        b=await db.brands.find_one({'id':data['brand_id']},{'_id':0,'slug':1,'title':1})
        data['brand']=b.get('slug') or b.get('title',{}).get('en','')
        data['brand_title']=b.get('title',{})
    if not data['brand_id']:data['brand']='';data['brand_title']={}
    if data['category_ids']:
        c=await db.product_categories.find_one({'id':data['category_ids'][0]},{'_id':0,'slug':1});data['category']=c['slug']
    else:data['category']=''
    return data

async def validate_licence_targets(product, definitions):
    """Repeat the compatibility check on publish, even if a definition changed after saving."""
    targets = set(product.get('eligible_tool_ids') or [])
    required = [d for d in definitions if d.get('requires_tool')]
    if required or product['product_type'] == 'update_license' or (
            product['product_type'] == 'support_license' and product.get('support_scope') in ('tool','both')):
        if not targets:
            fail(422,'LICENSE_TARGET_REQUIRED','Choose compatible products under Eligible customer tools before publishing.')
    for definition in required:
        if not targets.issubset(set(definition.get('eligible_product_ids') or [])):
            fail(422,'LICENSE_TARGET_MISMATCH','Review eligible products in Shop → Licences → Licence definitions.')
    if targets:
        count = await db.products.count_documents({'id':{'$in':list(targets),'$ne':product['id']},
            'product_type':{'$in':['physical','accessory','software']},'status':{'$nin':['archived','discontinued']}})
        if count != len(targets):
            fail(422,'LICENSE_TARGET_UNAVAILABLE','Replace missing or archived tools before publishing.')


@router.get('/products',response_model=Result)
async def products(q:str=Query('',max_length=100),status:str='',product_type:str='',brand_id:str=Query('',max_length=100),category_id:str=Query('',max_length=100),channel:Literal['','website','dealer','staff']='',currency:str=Query('',pattern=r'^(|[A-Z]{3})$'),price_min_minor:int|None=Query(None,ge=0,le=10000000000),price_max_minor:int|None=Query(None,ge=0,le=10000000000),stock_status:Literal['','in_stock','low_stock','out_of_stock']='',page:int=Query(1,ge=1),page_size:int=Query(25,ge=1,le=100),sort:Literal['updated','name','sku']='updated',user=Depends(current_user)):
    await action(user,'shop.products.view')
    if (price_min_minor is not None or price_max_minor is not None) and 'shop.pricing.view' not in permissions(user):
        fail(403,'PRICE_FILTER_FORBIDDEN','Viewing products by price requires pricing permission.')
    query=_products_query(q,status,product_type,brand_id,category_id,channel,currency,price_min_minor,price_max_minor)
    if stock_status:
        await action(user,'shop.inventory.view')
        from shop_inventory import stock_items_pipeline
        stock_rows=await db.products.aggregate([
            *stock_items_pipeline(query),{'$match':{'status':stock_status}},
            {'$group':{'_id':'$product_id'}},{'$limit':10001},
        ],allowDiskUse=True).to_list(10001)
        if len(stock_rows)>10000:fail(413,'STOCK_FILTER_TOO_BROAD','Add a product, brand or category filter before filtering stock status.')
        query={'$and':[query,{'id':{'$in':[row['_id'] for row in stock_rows]}}]}
    field,direction={'updated':('updated_at',-1),'name':('title.en',1),'sku':('sku',1)}[sort]
    total=await db.products.count_documents(query)
    rows=await db.products.find(query,{'_id':0}).sort(field,direction).skip((page-1)*page_size).limit(page_size).to_list(page_size)
    items=[product_projection(r,user) for r in rows]
    if rows and 'shop.inventory.view' in permissions(user):
        # Aggregate stock only for the current page and across active inventory
        # locations. The pipeline emits one row per tracked base product/variant.
        from shop_inventory import stock_items_pipeline
        summaries=await db.products.aggregate([
            *stock_items_pipeline({'id':{'$in':[row['id'] for row in rows]}},location_id=None),
            {'$group':{
                '_id':'$product_id',
                'on_hand':{'$sum':'$on_hand'},
                'reserved':{'$sum':'$reserved'},
                'available':{'$sum':'$available'},
                'tracked_items':{'$sum':1},
            }},
        ],allowDiskUse=True).to_list(len(rows))
        by_product={row['_id']:{key:row[key] for key in ('on_hand','reserved','available','tracked_items')} for row in summaries}
        for item in items:
            item['inventory_summary']=by_product.get(item['id'])
    return {'items':items,'total':total,'page':page,'page_size':page_size}

@router.get('/products/select',response_model=list[Result])
async def selectors(user=Depends(current_user),after:str|None=None):
    if not {'shop.products.view','shop.presentation.edit','customer.write'}&permissions(user):await action(user,'shop.products.view')
    query={'status':{'$nin':['archived','discontinued']}}
    fields={'_id':0,'id':1,'title':1,'sku':1,'product_type':1}
    if after:
        query.update({'id':{'$gt':after},'product_type':{'$in':['physical','software','accessory']}})
    else:
        fields.update({'brand_id':1,'brand':1,'image':1,'status':1,'support_scope':1,'variants':1,'publication.title':1})
    return await db.products.find(query,fields).sort('id',1).limit(500).to_list(500)

@router.get('/products/{id}',response_model=Result)
async def product(id:str,user=Depends(current_user)):
    await action(user,'shop.products.view');row=await db.products.find_one({'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Product not found.')
    return product_projection(row,user)

@router.post('/products',response_model=Result)
async def create_product(body:Product,user=Depends(current_user)):
    await action(user,'shop.products.create');data=await prepare(body.model_dump(exclude={'revision'}),user)
    row=document(**data,status='draft',workflow='draft',publication=None,revision=1,created_by=user['id'],commerce_schema_version=1)
    # Empty arrays collide in the unique sparse multikey index. Omit absent lookup keys.
    if not row.get('barcode_keys'):row.pop('barcode_keys',None)
    try:await db.products.insert_one(row.copy())
    except DuplicateKeyError as exc:duplicate_key_failure(exc)
    await audit(user,'shop.product_created','product',row['id'])
    await event('catalogue.draft_created',None,row['id']);return product_projection(row,user)

@router.put('/products/{id}',response_model=Result)
async def update_product(id:str,body:Product,user=Depends(current_user)):
    await action(user,'shop.products.edit');old=await db.products.find_one({'id':id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Product not found.')
    data=await prepare(body.model_dump(exclude={'revision'}),user,old)
    keys=[]
    if old.get('stock_tracking') and not data['stock_tracking']:keys.append(f'{id}:base')
    updated_variants={v['id']:v for v in data.get('variants',[])}
    for variant in old.get('variants',[]):
        if variant.get('id') and variant.get('stock_tracking') and not updated_variants.get(variant['id'],{}).get('stock_tracking'):
            keys.append(f"{id}:variant:{variant['id']}")
    if keys and await db.inventory_accounts.find_one({'stock_key':{'$in':keys},'$or':[{'on_hand':{'$gt':0}},{'reserved':{'$gt':0}}]},{'_id':0,'id':1}):
        fail(409,'STOCK_REMAINS','Clear on-hand and reserved stock before disabling tracking.')
    product_filter={'id':id,'revision':body.revision}
    if old.get('inventory_revision') is None:product_filter['$or']=[{'inventory_revision':{'$exists':False}},{'inventory_revision':0}]
    else:product_filter['inventory_revision']=old['inventory_revision']
    change={'$set':{**data,'status':'draft','workflow':'draft','updated_at':now(),'updated_by':user['id']},'$inc':{'revision':1}}
    if not data.get('barcode_keys'):
        change['$set'].pop('barcode_keys',None)
        change['$unset']={'barcode_keys':''}
    try:result=await db.products.update_one(product_filter,change)
    except DuplicateKeyError as exc:duplicate_key_failure(exc)
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Product changed. Reload before saving.')
    await db.product_revisions.insert_one(document(product_id=id,snapshot=old,actor_id=user['id']))
    await audit(user,'shop.product_updated','product',id,after={'changed_fields':[k for k in data if data[k]!=old.get(k)]})
    return await product(id,user)

class ProductAction(Input):
    action:Literal['publish','unpublish','archive','discontinue']
    revision:int
    reason:str=Field(min_length=5,max_length=1000)

@router.post('/products/{id}/action',response_model=Result)
async def product_action(id:str,body:ProductAction,user=Depends(current_user)):
    await action(user,'shop.products.publish' if body.action in ('publish','unpublish') else 'shop.products.edit')
    old=await db.products.find_one({'id':id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Product not found.')
    values={'updated_at':now()}
    if body.action=='publish':
        localized_validate(old,True)
        if not old.get('brand_id') or not old.get('category_ids'):fail(422,'TAXONOMY_REQUIRED','Select a brand and product category before publication.')
        if old.get('product_type')=='unclassified':fail(422,'PRODUCT_TYPE_REQUIRED','Classify this legacy product before publication.')
        if old.get('purchase_mode')=='purchase' and old.get('price_minor',0)<=0 and not old.get('variants'):fail(422,'PRICE_REQUIRED','Set an approved sale price or use enquiry-only availability.')
        if old.get('product_type')=='bundle':
            components=old.get('bundle_components',[])
            if not components:fail(422,'BUNDLE_COMPONENTS_REQUIRED','Add at least one product to the bundle before publication.')
            if old.get('purchase_mode')!='enquiry':fail(422,'BUNDLE_CHECKOUT_GATED','Bundles remain enquiry-only until component pricing, stock reservation and fulfilment are implemented.')
            public_components=[]
            for component in components:
                source=await db.products.find_one({'id':component['product_id'],'status':'published','product_type':{'$ne':'bundle'}},{'_id':0,'id':1,'publication':1})
                if not source or not source.get('publication'):fail(422,'BUNDLE_COMPONENT_UNPUBLISHED','Publish each bundle component before publishing the bundle.')
                public_components.append(_public_bundle_component(component,source['publication']))
        else:public_components=None
        if old.get('product_type') in ('update_license','support_license','subscription'):
            if not old.get('license_definition_ids'):fail(422,'LICENSE_DEFINITION_REQUIRED','Select what this license/subscription product grants before publication.')
            definitions=await db.license_definitions.find({'id':{'$in':old['license_definition_ids']},'status':'active'},{'_id':0,'requires_tool':1,'eligible_product_ids':1,'entitlement_kind':1,'support_scope':1}).to_list(15)
            if len(definitions)!=len(old['license_definition_ids']):fail(422,'LICENSE_DEFINITION_REQUIRED','Select active license definitions.')
            await validate_licence_targets(old, definitions)
            for definition in definitions:
                if old['product_type']=='support_license' and definition.get('entitlement_kind')=='support' and definition.get('support_scope','customer')!=old.get('support_scope'):
                    fail(422,'SUPPORT_SCOPE_MISMATCH','The support definition and product must have matching coverage.')
        published={k:v for k,v in old.items() if k not in ('_id','publication','sku_keys','barcode_keys','cost_price_minor','internal_supplier_notes','created_by','updated_by','inventory_revision')}
        if public_components is not None:published['bundle_components']=public_components
        published['variants']=[{k:v for k,v in item.items() if k!='cost_price_minor'} for item in old.get('variants',[])]
        published.update(kind='products',published_at=now())
        values.update(status='published',workflow='published',publication=published,reviewed_by=user['id'],published_at=now())
    else:values.update(status={'unpublish':'draft','archive':'archived','discontinue':'discontinued'}[body.action],workflow='draft' if body.action=='unpublish' else 'archived',publication=None)
    result=await db.products.update_one({'id':id,'revision':body.revision},{'$set':values,'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Product changed. Reload before applying this action.')
    if body.action=='publish' and old.get('publication') and old['publication']['slug']!=old['slug']:
        for prefix in ('','/el'):await db.redirects.update_one({'old_path':prefix+'/products/'+old['publication']['slug']},{'$set':{'destination':prefix+'/products/'+old['slug'],'status':301,'active':True,'updated_at':now()}},upsert=True)
    await db.product_revisions.insert_one(document(product_id=id,snapshot=old,actor_id=user['id'],action=body.action))
    await audit(user,'shop.product_'+body.action,'product',id,after={'reason':body.reason})
    await event('catalogue.published' if body.action=='publish' else 'catalogue.withdrawn',None,id)
    return await product(id,user)

class Duplicate(Input):
    sku:str=Field(min_length=2,max_length=80)
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')

@router.post('/products/{id}/duplicate',response_model=Result)
async def duplicate(id:str,body:Duplicate,user=Depends(current_user)):
    await action(user,'shop.products.create');old=await product(id,user)
    data={k:old[k] for k in Product.model_fields if k in old};data.update(sku=body.sku,slug=body.slug,revision=1,variants=[])
    return await create_product(Product(**data),user)

@router.get('/products/{id}/history',response_model=list[Result])
async def history(id:str,user=Depends(current_user)):
    await action(user,'shop.audit.view');await product(id,user)
    rows=await db.product_revisions.find({'product_id':id},{'_id':0}).sort('created_at',-1).limit(100).to_list(100)
    return [{**r,'snapshot':product_projection(r['snapshot'],user)} for r in rows]

@router.get('/export/products.csv')
async def export_products(user=Depends(current_user)):
    await action(user,'shop.products.view');rows=await db.products.find({},{'_id':0}).limit(10000).to_list(10000)
    out=io.StringIO();w=csv.writer(out);w.writerow(['id','sku','name_en','name_el','slug','product_type','brand_id','category_ids','price_minor','currency','status','bundle_components','eligible_tool_ids'])
    for p in rows:
        vals=[p['id'],p['sku'],p.get('title',{}).get('en',''),p.get('title',{}).get('el',''),p.get('slug',''),p.get('product_type'),p.get('brand_id'),'|'.join(p.get('category_ids',[])),p.get('price_minor',0),p.get('currency','EUR'),p.get('status'),json.dumps(p.get('bundle_components',[]),ensure_ascii=False,separators=(',',':')),'|'.join(p.get('eligible_tool_ids',[]))]
        w.writerow(["'"+str(v) if str(v).startswith(('=','+','-','@')) else v for v in vals])
    await audit(user,'shop.products_exported','products',after={'count':len(rows)})
    return Response('\ufeff'+out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=rteq-products.csv'})

class Bulk(Input):
    items:list[dict]=Field(min_length=1,max_length=100)
    action:Literal['publish','unpublish','archive']
    reason:str=Field(min_length=5,max_length=1000)

@router.post('/products/bulk',response_model=Result)
async def bulk(body:Bulk,user=Depends(current_user)):
    from fastapi import HTTPException
    await action(user,'shop.products.edit' if body.action=='archive' else 'shop.products.publish')
    result=[]
    for item in body.items:
        if set(item)!={'id','revision'} or not isinstance(item['id'],str) or not isinstance(item['revision'],int):fail(422,'INVALID_ITEM','Each bulk item needs an ID and revision.')
    for item in body.items:
        try:await product_action(item['id'],ProductAction(action=body.action,reason=body.reason,revision=item['revision']),user);result.append({'id':item['id'],'ok':True})
        except HTTPException as e:result.append({'id':item['id'],'ok':False,'error':e.detail})
    return {'results':result}

@router.post('/import/products/preview',response_model=Result)
async def import_preview(file:UploadFile=File(...),user=Depends(current_user)):
    await action(user,'shop.products.create');raw=await file.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:fail(422,'IMPORT_TOO_LARGE','CSV imports are limited to 2 MB.')
    try:records=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    except (UnicodeError,csv.Error):fail(422,'INVALID_CSV','Upload a UTF-8 CSV file.')
    if not records or len(records)>100:fail(422,'IMPORT_ROW_LIMIT','Import 1–100 products per batch.')
    candidates=[];errors=[];seen=set()
    from fastapi import HTTPException
    for index,r in enumerate(records,2):
        try:
            if r.get('id'):raise ValueError('Imports create new drafts only; remove existing IDs and use new SKUs/slugs.')
            components=json.loads(r.get('bundle_components') or '[]')
            if not isinstance(components,list):raise ValueError('Bundle components must be a JSON array.')
            p=Product(title={'en':r.get('name_en',''),'el':r.get('name_el','')},slug=r.get('slug',''),sku=r.get('sku',''),product_type=r.get('product_type') or 'physical',brand_id=r.get('brand_id') or None,category_ids=[v.strip() for v in (r.get('category_ids') or '').split('|') if v.strip()],price_minor=int(r.get('price_minor') or 0),bundle_components=components,eligible_tool_ids=[v.strip() for v in (r.get('eligible_tool_ids') or '').split('|') if v.strip()])
            data=await prepare(p.model_dump(exclude={'revision'}),user)
            if data['sku'] in seen:raise ValueError('Duplicate SKU within the import.')
            if await db.products.find_one({'$or':[{'sku':data['sku']},{'slug':data['slug']}]},{'_id':0,'id':1}):raise ValueError('SKU or slug already exists.')
            seen.add(data['sku']);candidates.append(p.model_dump())
        except (ValueError,HTTPException) as e:errors.append({'row':index,'message':str(e.detail.get('message')) if isinstance(e,HTTPException) else str(e)[:300]})
    batch=document(created_by=user['id'],rows=candidates,errors=errors,status='preview')
    await db.shop_imports.insert_one(batch.copy())
    return {'id':batch['id'],'valid_count':len(candidates),'errors':errors,'preview':[{'sku':r['sku'],'title':r['title']} for r in candidates]}

@router.post('/import/products/{id}/commit',response_model=Result)
async def import_commit(id:str,user=Depends(current_user)):
    await action(user,'shop.products.create');batch=await db.shop_imports.find_one({'id':id,'created_by':user['id']},{'_id':0})
    if not batch:fail(404,'NOT_FOUND','Import preview not found.')
    if batch['errors']:fail(422,'IMPORT_HAS_ERRORS','Correct every validation error before importing.')
    if batch['status']!='preview':fail(409,'IMPORT_ALREADY_HANDLED','This import batch was already submitted.')
    lock=await db.shop_imports.update_one({'id':id,'status':'preview'},{'$set':{'status':'processing'}})
    if not lock.modified_count:fail(409,'IMPORT_ALREADY_HANDLED','This batch is already processing.')
    results=[]
    from fastapi import HTTPException
    from pymongo.errors import DuplicateKeyError
    for r in batch['rows']:
        try:p=await create_product(Product(**r),user);results.append({'sku':r['sku'],'id':p['id'],'ok':True})
        except (HTTPException,DuplicateKeyError):results.append({'sku':r['sku'],'ok':False,'error':'Record changed or conflicted after preview; this row was not imported.'})
    await db.shop_imports.update_one({'id':id},{'$set':{'status':'completed','results':results,'completed_at':now()}})
    return {'results':results}
