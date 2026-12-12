"""Verified vehicle hierarchy and file-service compatibility catalogue.

Vehicle records here describe catalogue facts only. They do not assert that an
unreviewed variant is supported, and they contain no customer VIN or plate data.
"""
import csv
import io
import re
import asyncio
from pymongo import UpdateOne
from vehicle_directory import STARTER_MAKES, directory_rows, label_slug
import json
import unicodedata
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field, ValidationError, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import client, db, Input, Result, document, now, fail, require, audit, staff

router = APIRouter(prefix='/tuning-catalog')

VehicleType = Literal['car', 'van', 'truck', 'bus', 'motorcycle', 'agricultural', 'marine', 'construction', 'industrial', 'atv', 'other']
RecordState = Literal['active', 'inactive', 'archived']
CompatibilityState = Literal['confirmed', 'needs_review', 'unsupported', 'restricted']


class Versioned(Input):
    record_version: int | None = Field(default=None, ge=1)


class Make(Versioned):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    aliases: list[str] = Field(default_factory=list, max_length=30)
    vehicle_types: list[VehicleType] = Field(default_factory=lambda: ['car'], max_length=11)
    status: RecordState = 'active'

    @model_validator(mode='after')
    def normalized(self):
        self.aliases = list(dict.fromkeys(x.strip() for x in self.aliases if x.strip()))
        self.vehicle_types = list(dict.fromkeys(self.vehicle_types))
        if not self.vehicle_types:
            raise ValueError('Select at least one vehicle type.')
        return self


class Model(Versioned):
    vehicle_types: list[VehicleType] = Field(default_factory=list, max_length=11)
    make_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    aliases: list[str] = Field(default_factory=list, max_length=30)
    status: RecordState = 'active'

    @model_validator(mode='after')
    def normalize_aliases(self):
        self.aliases = list(dict.fromkeys(x.strip() for x in self.aliases if x.strip()))
        return self


class Variant(Versioned):
    model_id: str = Field(min_length=1, max_length=100)
    generation: str = Field(default='', max_length=100)
    name: str = Field(min_length=1, max_length=140)
    model_year_start: int | None = Field(default=None, ge=1886, le=2100)
    model_year_end: int | None = Field(default=None, ge=1886, le=2100)
    production_year_start: int | None = Field(default=None, ge=1886, le=2100)
    production_year_end: int | None = Field(default=None, ge=1886, le=2100)
    market: str = Field(default='', max_length=80)
    body_style: str = Field(default='', max_length=80)
    drivetrain: str = Field(default='', max_length=80)
    fuel_type: str = Field(default='', max_length=80)
    displacement_cc: int | None = Field(default=None, ge=0, le=20000)
    engine_code: str = Field(default='', max_length=100)
    cylinders: int | None = Field(default=None, ge=0, le=32)
    power_kw: int | None = Field(default=None, ge=0, le=5000)
    transmission: str = Field(default='', max_length=100)
    verification_state: Literal['needs_review', 'confirmed'] = 'needs_review'
    source_reference: str = Field(default='', max_length=500)
    confidence: int | None = Field(default=None, ge=0, le=100)
    verified_on: str = Field(default='', max_length=10)
    provider_ids: dict[str, str] = Field(default_factory=dict, max_length=20)
    status: RecordState = 'active'

    @model_validator(mode='after')
    def years_are_ordered(self):
        for start, end in (('model_year_start', 'model_year_end'), ('production_year_start', 'production_year_end')):
            first, last = getattr(self, start), getattr(self, end)
            if first and last and last < first:
                raise ValueError('Year range end must follow its start.')
        if self.verified_on:
            date.fromisoformat(self.verified_on)
        if bool(self.source_reference) != bool(self.verified_on):
            raise ValueError('Variant source and verification date must be provided together.')
        if self.confidence is not None and not (self.source_reference and self.verified_on):
            raise ValueError('Variant confidence requires a source and verification date.')
        if self.verification_state == 'confirmed' and not (self.source_reference and self.verified_on and self.confidence is not None):
            raise ValueError('Confirmed variant data requires a source, confidence and verification date.')
        normalized_ids = {}
        for provider, external_id in self.provider_ids.items():
            key = provider.strip().casefold() if isinstance(provider, str) else ''
            value = external_id.strip() if isinstance(external_id, str) else ''
            if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,39}', key):
                raise ValueError('Provider names must use letters, numbers, dots, underscores or hyphens.')
            if not value or len(value) > 160:
                raise ValueError('External provider IDs must be 1–160 characters.')
            if key in normalized_ids:
                raise ValueError('A provider can have only one ID for this variant.')
            normalized_ids[key] = value
        self.provider_ids = normalized_ids
        return self


class ControlUnit(Versioned):
    variant_id: str = Field(min_length=1, max_length=100)
    unit_type: Literal['ecu', 'tcu']
    manufacturer: str = Field(min_length=1, max_length=100)
    model: str = Field(default='', max_length=120)
    hardware_ids: list[str] = Field(default_factory=list, max_length=30)
    software_ids: list[str] = Field(default_factory=list, max_length=50)
    calibration_ids: list[str] = Field(default_factory=list, max_length=50)
    read_methods: list[str] = Field(default_factory=list, max_length=30)
    write_methods: list[str] = Field(default_factory=list, max_length=30)
    verification_state: Literal['confirmed', 'needs_review', 'unsupported'] = 'needs_review'
    source_reference: str = Field(default='', max_length=500)
    verified_on: str = Field(default='', max_length=10)
    status: RecordState = 'active'

    @model_validator(mode='after')
    def normalize_identifiers(self):
        for field in ('hardware_ids', 'software_ids', 'calibration_ids', 'read_methods', 'write_methods'):
            values = [x.strip() for x in getattr(self, field) if x.strip()]
            setattr(self, field, list(dict.fromkeys(values)))
        if self.verified_on:
            date.fromisoformat(self.verified_on)
        if self.verification_state in {'confirmed', 'unsupported'} and (not self.source_reference or not self.verified_on):
            raise ValueError('Reviewed control units require a source and verification date.')
        return self


class CompatibilityRule(Versioned):
    service_id: str = Field(min_length=1, max_length=100)
    variant_id: str = Field(min_length=1, max_length=100)
    control_unit_id: str | None = Field(default=None, max_length=100)
    state: CompatibilityState = 'needs_review'
    confidence: int | None = Field(default=None, ge=0, le=100)
    source_reference: str = Field(default='', max_length=500)
    verified_on: str = Field(default='', max_length=10)
    internal_notes: str = Field(default='', max_length=2000)

    @model_validator(mode='after')
    def verified_rules_have_evidence(self):
        if self.verified_on:
            date.fromisoformat(self.verified_on)
        if self.state in {'confirmed', 'unsupported', 'restricted'} and (not self.source_reference or not self.verified_on):
            raise ValueError('Reviewed compatibility requires a source and verification date.')
        return self


def vehicle_csv_rows(source: str) -> list[dict]:
    """Accept an explicit flat schema. Verification and eligibility are never file inputs."""
    if len(source.encode('utf-8')) > 1_000_000 or '\x00' in source:
        raise ValueError('Use a UTF-8 catalogue CSV up to 1 MB without null characters.')
    required = {'vehicle_type', 'make', 'model', 'variant'}
    optional = {'make_slug', 'model_slug', 'generation', 'model_year_start', 'model_year_end',
                'production_year_start', 'production_year_end', 'engine_code', 'fuel_type', 'power_kw',
                'transmission', 'market', 'displacement_cc', 'cylinders', 'body_style', 'drivetrain', 'source_reference', 'verified_on'}
    result, categories = [], {}
    try:
        reader = csv.reader(io.StringIO(source.lstrip('\ufeff'), newline=''), strict=True)
        headers = [name.strip().lower() for name in next(reader, [])]
        if len(set(headers)) != len(headers) or not required <= set(headers) or set(headers) - required - optional:
            raise ValueError('Check the CSV headers against the catalogue template.')
        for values in reader:
            if not values:
                continue
            if len(result) >= 500 or len(values) != len(headers):
                raise ValueError(f'Check column count and the 500 row limit at line {reader.line_num}.')
            row = {key: value.strip() for key, value in zip(headers, values)}
            kind = row.pop('vehicle_type').lower()
            make, model, name = row.pop('make'), row.pop('model'), row.pop('variant')
            slug = row.pop('make_slug', '') or label_slug(make)
            model_slug = row.pop('model_slug', '') or label_slug(model)
            kinds = categories.setdefault(slug, [])
            if kind not in kinds:
                kinds.append(kind)
            result.append({'make': {'name':make, 'slug':slug, 'vehicle_types':kinds},
                           'model': {'name':model, 'slug':model_slug, 'vehicle_types':[kind]},
                           'variant': {'name':name, **{k:v for k,v in row.items() if v}}})
    except csv.Error as exc:
        raise ValueError('Invalid CSV quoting or field size.') from exc
    return result


class VehicleImportPreviewRequest(Input):
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=500)

    @model_validator(mode='before')
    @classmethod
    def from_upload(cls, value):
        if isinstance(value, dict) and set(value) == {'csv'} and isinstance(value['csv'], str):
            return {'rows': vehicle_csv_rows(value['csv'])}
        return value


class VehicleImportCommitRequest(Input):
    preview_id: str = Field(min_length=1, max_length=100)


class VehicleMergeRequest(Input):
    entity: Literal['make', 'model', 'variant']
    source_id: str = Field(min_length=1, max_length=100)
    target_id: str = Field(min_length=1, max_length=100)
    source_version: int = Field(ge=1)
    target_version: int = Field(ge=1)


def variant_provider_id_keys(provider_ids: dict[str, str]) -> list[str]:
    return sorted(f'{provider}:{external_id.casefold()}' for provider, external_id in provider_ids.items())


def variant_dedupe_key(row: dict, model_id: str | None = None) -> str:
    return _key(model_id or row.get('model_id'), row.get('generation'), row.get('name'),
        str(row.get('model_year_start')), str(row.get('model_year_end')), row.get('market'), row.get('engine_code'))


def variant_identity_key(row: dict) -> str:
    return _key(row.get('generation'), row.get('name'), str(row.get('model_year_start')),
        str(row.get('model_year_end')), row.get('market'), row.get('engine_code'))


def control_unit_dedupe_key(row: dict, variant_id: str | None = None) -> str:
    return _key(variant_id or row.get('variant_id'), row.get('unit_type'), row.get('manufacturer'), row.get('model'),
        'hw', *sorted(row.get('hardware_ids') or []), 'sw', *sorted(row.get('software_ids') or []),
        'cal', *sorted(row.get('calibration_ids') or []))


def compatibility_rule_key(row: dict, variant_id: str | None = None) -> str:
    return _key(row.get('service_id'), variant_id or row.get('variant_id'), row.get('control_unit_id') or '*')


def merge_aliases(target_name: str, target_aliases: list[str], source_name: str, source_slug: str,
        source_aliases: list[str]) -> list[str]:
    values = []
    seen = {target_name.strip().casefold()}
    for value in [*(target_aliases or []), source_name, source_slug, *(source_aliases or [])]:
        value = value.strip() if isinstance(value, str) else ''
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            values.append(value)
    if len(values) > 30:
        fail(409, 'MERGE_ALIAS_LIMIT', 'This merge would exceed the 30-alias limit. Reduce aliases before merging.')
    return values


def model_categories(make, model):
    allowed = make.get('vehicle_types', [])
    selected = list(dict.fromkeys(model.get('vehicle_types', [])))
    if not selected and len(allowed) == 1:
        return allowed
    if not selected or not set(selected).issubset(allowed):
        raise ValueError('Choose vehicle types supported by this make.')
    return selected


def normalize_vehicle_import_row(raw: dict) -> dict:
    if (not isinstance(raw, dict) or set(raw) != {'make', 'model', 'variant'}
            or not all(isinstance(raw[key], dict) for key in ('make', 'model', 'variant'))):
        raise ValueError('Each row must contain make, model and variant objects only.')
    make = Make.model_validate({**raw['make'], 'status': 'active'}).model_dump(exclude={'record_version'})
    model = Model.model_validate({**raw['model'], 'make_id': 'pending-make', 'status': 'active'}).model_dump(
        exclude={'record_version', 'make_id'})
    model['vehicle_types'] = model_categories(make, model)
    variant = Variant.model_validate({
        **raw['variant'], 'model_id': 'pending-model', 'verification_state': 'needs_review', 'status': 'active',
    }).model_dump(exclude={'record_version', 'model_id'})
    return {'make': make, 'model': model, 'variant': variant}


def _key(*parts: str) -> str:
    normalized = [str(part or '').strip().casefold() for part in parts]
    return sha256(json.dumps(normalized, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def choose_rule(rules: list[dict], control_unit_id: str | None) -> dict | None:
    """Use exact ECU/TCU fitment before an explicitly broad variant rule."""
    if control_unit_id:
        exact = next((row for row in rules if row.get('control_unit_id') == control_unit_id), None)
        if exact:
            return exact
    return next((row for row in rules if not row.get('control_unit_id')), None)


def _normalized_vehicle_name(value: str) -> str:
    ascii_value = unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]+', '', ascii_value.casefold())


def vehicle_matches_catalog(vehicle: dict, make: dict, model: dict, variant: dict | None = None) -> bool:
    make_values = [make.get('name', ''), *make.get('aliases', [])]
    model_values = [model.get('name', ''), *model.get('aliases', [])]
    if (_normalized_vehicle_name(vehicle.get('make', '')) not in {_normalized_vehicle_name(x) for x in make_values}
            or _normalized_vehicle_name(vehicle.get('model', '')) not in {_normalized_vehicle_name(x) for x in model_values}):
        return False
    if variant:
        year=vehicle.get('year')
        year_start,year_end=variant.get('model_year_start'),variant.get('model_year_end')
        if year and (not year_start or (year_end and year>year_end) or year<year_start):return False
        for customer_key,catalog_key in (('engine','engine_code'),('fuel_type','fuel_type')):
            customer_value, catalog_value=vehicle.get(customer_key),variant.get(catalog_key)
            if customer_value and (not catalog_value or _normalized_vehicle_name(customer_value)!=_normalized_vehicle_name(catalog_value)):
                return False
    return True


async def variant_matches_customer_vehicle(vehicle: dict, variant_id: str, session=None) -> bool:
    variant_id = await canonical_vehicle_variant_id(variant_id, session=session)
    variant = await db.vehicle_variants.find_one({'id': variant_id, 'status': 'active'},
        {'_id': 0, 'model_id': 1, 'model_year_start': 1, 'model_year_end': 1, 'engine_code': 1, 'fuel_type': 1}, session=session)
    model = await db.vehicle_models.find_one({'id': variant.get('model_id') if variant else None, 'status': 'active'},
        {'_id': 0, 'make_id': 1, 'name': 1, 'aliases': 1}, session=session)
    make = await db.vehicle_makes.find_one({'id': model.get('make_id') if model else None, 'status': 'active'},
        {'_id': 0, 'name': 1, 'aliases': 1}, session=session)
    return bool(variant and model and make and vehicle_matches_catalog(vehicle, make, model, variant))


async def canonical_vehicle_variant_id(variant_id: str, session=None) -> str | None:
    """Resolve a merged variant ID while keeping stored order snapshots stable."""
    seen = set()
    current_id = variant_id
    for _ in range(8):
        if not current_id or current_id in seen:
            return None
        seen.add(current_id)
        row = await db.vehicle_variants.find_one({'id': current_id},
            {'_id': 0, 'id': 1, 'status': 1, 'merged_into': 1}, session=session)
        if not row:
            return None
        if row.get('status') != 'archived':
            return row['id']
        current_id = row.get('merged_into')
    return None


async def init_catalog():
    """Add missing names only. Never reactivate archived or rewrite staff-managed records."""
    source = 'RTEQ starter directory'
    slugs = [slug for slug, _, _ in STARTER_MAKES]
    async def current_makes():
        return await db.vehicle_makes.find({'$or': [
            {'slug': {'$in': slugs}}, {'directory_key': {'$in': slugs}},
            {'slug_key': {'$in': slugs}}]},
            {'_id': 0, 'id': 1, 'slug': 1, 'slug_key':1, 'directory_key':1, 'source':1,
             'catalogue_only':1, 'name':1, 'vehicle_types':1, 'status':1, 'record_version':1}).to_list(None)
    existing_makes = await current_makes()
    claimed = {row.get(key) for row in existing_makes for key in ('slug', 'slug_key', 'directory_key')}
    writes = []
    for slug, name, types in STARTER_MAKES:
        if slug in claimed:
            continue
        row = document(name=name, slug=slug, slug_key=slug, directory_key=slug, aliases=[],
                       vehicle_types=types.split(','), status='active', source=source, catalogue_only=True)
        writes.append(UpdateOne({'slug': slug}, {'$setOnInsert': row}, upsert=True))
    if writes:
        await db.vehicle_makes.bulk_write(writes)
        existing_makes = await current_makes()
    makes = {m['slug']: m for m in existing_makes if m.get('slug') in slugs
             and m.get('directory_key', m['slug']) == m['slug']}
    repairs = []
    for slug, name, types in STARTER_MAKES:
        make = makes.get(slug)
        if not make:
            continue
        if make.get('source') == source and make.get('catalogue_only') and not make.get('directory_key'):
            repairs.append(UpdateOne({'id': make['id'], 'directory_key':{'$exists':False}},
                                     {'$set': {'directory_key': slug}}))
        if not make.get('slug_key'):
            repairs.append(UpdateOne({'id': make['id']}, {'$set': {'slug_key': slug}}))
        if (make.get('source') == source and make.get('catalogue_only') and make.get('record_version') == 1
                and make.get('status') == 'active' and make.get('name') == name
                and not set(types.split(',')).issubset(make.get('vehicle_types', []))):
            repairs.append(UpdateOne({'id': make['id'], 'record_version': 1, 'status': 'active'},
                                     {'$addToSet': {'vehicle_types': {'$each': types.split(',')}}}))
            make['vehicle_types'] = list(dict.fromkeys([*make.get('vehicle_types', []), *types.split(',')]))
        if make.get('name', '').casefold() != name.casefold():
            makes.pop(slug, None)
    if repairs:
        await db.vehicle_makes.bulk_write(repairs)
    known, seeded = set(), set()
    async for m in db.vehicle_models.find({'make_id': {'$in': [m['id'] for m in makes.values()]}},
            {'_id': 0, 'make_id': 1, 'name': 1, 'slug': 1, 'aliases': 1, 'directory_key': 1}):
        if m.get('directory_key'):
            seeded.add(m['directory_key'])
        for n in (m.get('name'), m.get('slug'), *(m.get('aliases') or [])):
            if n:
                known.add((m['make_id'], str(n).casefold()))
    models = []
    for make_slug, category, name, slug in directory_rows():
        make = makes.get(make_slug)
        if not make or make.get('status') != 'active' or category not in make.get('vehicle_types', []):
            continue
        make_id = make['id']
        directory_key = make_slug + '/' + slug
        if directory_key in seeded or (make_id, name.casefold()) in known or (make_id, slug) in known:
            continue
        key = _key(make_id, slug)
        model = document(make_id=make_id, name=name, slug=slug, slug_key=slug, aliases=[],
            vehicle_types=[category], status='active', source=source, catalogue_only=True,
            directory_key=directory_key, dedupe_key=key)
        models.append(UpdateOne({'dedupe_key': key}, {'$setOnInsert': model}, upsert=True))
    if models:
        await db.vehicle_models.bulk_write(models)


async def _access(user, write=False):
    if not staff(user):
        fail(403, 'STAFF_ONLY', 'The vehicle catalogue is available to authorized staff only.')
    await require(user, 'tuning.catalog.manage' if write else 'tuning.catalog.read')


async def _all(collection, query, limit=500, sort='name'):
    return await db[collection].find(query, {'_id': 0}).sort(sort, 1).limit(limit).to_list(limit)


@router.get('/quality-report', response_model=Result)
async def quality_report(user=Depends(current_user)):
    """Report catalogue completeness gaps; this never asserts fitment or legality."""
    await _access(user)
    active={'status':'active'}
    missing_year={'status':'active','$or':[{'model_year_start':None},{'model_year_end':None}]}
    missing_engine={'status':'active','$or':[{'engine_code':None},{'engine_code':''}]}
    missing_fuel={'status':'active','$or':[{'fuel_type':None},{'fuel_type':''}]}
    missing_market={'status':'active','$or':[{'market':None},{'market':''}]}
    variants_needs_review={'status':'active','$or':[{'verification_state':None},{'verification_state':'needs_review'}]}
    variants_confirmed_missing_evidence={'status':'active','verification_state':'confirmed','$or':[
        {'source_reference':None},{'source_reference':''},{'verified_on':None},{'verified_on':''},{'confidence':None}]}
    missing_hw={'status':'active','$or':[{'hardware_ids':None},{'hardware_ids':{'$size':0}}]}
    missing_sw={'status':'active','$or':[{'software_ids':None},{'software_ids':{'$size':0}}]}
    missing_evidence={'state':{'$in':['confirmed','unsupported','restricted']},'$or':[
        {'source_reference':None},{'source_reference':''},{'verified_on':None},{'verified_on':''}]}
    uncovered=await db.vehicle_variants.aggregate([
        {'$match':active},
        {'$lookup':{'from':'vehicle_control_units','let':{'variant_id':'$id'},'pipeline':[
            {'$match':{'$expr':{'$and':[{'$eq':['$variant_id','$$variant_id']},{'$eq':['$status','active']}]}}},
            {'$limit':1},
        ],'as':'_control_units'}},
        {'$match':{'_control_units':{'$size':0}}},
        {'$count':'count'},
    ]).to_list(1)
    queries={
        'active_makes':db.vehicle_makes.count_documents(active),
        'active_models':db.vehicle_models.count_documents(active),
        'active_variants':db.vehicle_variants.count_documents(active),
        'variants_missing_model_years':db.vehicle_variants.count_documents(missing_year),
        'variants_missing_engine_codes':db.vehicle_variants.count_documents(missing_engine),
        'variants_missing_fuel_types':db.vehicle_variants.count_documents(missing_fuel),
        'variants_missing_markets':db.vehicle_variants.count_documents(missing_market),
        'variants_needs_review':db.vehicle_variants.count_documents(variants_needs_review),
        'variants_confirmed_missing_evidence':db.vehicle_variants.count_documents(variants_confirmed_missing_evidence),
        'active_control_units':db.vehicle_control_units.count_documents(active),
        'control_units_needs_review':db.vehicle_control_units.count_documents({**active,'verification_state':'needs_review'}),
        'control_units_missing_hardware_ids':db.vehicle_control_units.count_documents(missing_hw),
        'control_units_missing_software_ids':db.vehicle_control_units.count_documents(missing_sw),
        'compatibility_needs_review':db.file_service_compatibility.count_documents({'state':'needs_review'}),
        'compatibility_missing_evidence':db.file_service_compatibility.count_documents(missing_evidence),
    }
    counts=dict(zip(queries,await asyncio.gather(*queries.values())))
    counts['variants_without_control_units']=uncovered[0]['count'] if uncovered else 0
    return {'counts':counts,'generated_at':now(),'scope':'active catalogue records; no compatibility or lawful-service approval implied'}


async def _history(entity_type, entity_id, actor_id, action, before=None, after=None, session=None):
    row = document(entity_type=entity_type, entity_id=entity_id,
        action=action, actor_id=actor_id, before=before, after=after)
    if session is None:
        await db.vehicle_catalog_history.insert_one(row)
    else:
        await db.vehicle_catalog_history.insert_one(row, session=session)


async def _unique(collection, field, value, record_id=None, code='DUPLICATE_RECORD', message='A matching record already exists.'):
    query = {field: value}
    if record_id:
        query['id'] = {'$ne': record_id}
    if await db[collection].find_one(query, {'_id': 0, 'id': 1}):
        fail(409, code, message)

async def _check_variant_provider_ids(provider_ids, record_id=None):
    for key in variant_provider_id_keys(provider_ids):
        await _unique('vehicle_variants','provider_id_keys',key,record_id,
            code='DUPLICATE_PROVIDER_ID',message='This external provider ID is already mapped to another vehicle variant.')


def _raise_variant_duplicate(exc):
    key_pattern=(getattr(exc,'details',None) or {}).get('keyPattern') or {}
    if 'provider_id_keys' in key_pattern:
        fail(409,'DUPLICATE_PROVIDER_ID','This external provider ID is already mapped to another vehicle variant.')
    fail(409,'DUPLICATE_VARIANT','This vehicle variant already exists.')


def _catalogue_import_error(exc):
    if isinstance(exc, ValidationError):
        return '; '.join(error['msg'] for error in exc.errors()[:3])
    return str(exc)[:240]


def _vehicle_import_label(row):
    return ' '.join(row[key].get('name', '') for key in ('make', 'model', 'variant')).strip()


@router.post('/vehicle-import/preview')
async def preview_vehicle_import(body: VehicleImportPreviewRequest, user=Depends(current_user)):
    await _access(user, True)
    if len(json.dumps(body.rows, ensure_ascii=False).encode('utf-8')) > 1_000_000:
        fail(413, 'IMPORT_TOO_LARGE', 'Catalogue import must be smaller than 1 MB.')
    normalized, row_results = [], []
    for row_number, raw in enumerate(body.rows, start=1):
        try:
            normalized.append({'row_number': row_number, **normalize_vehicle_import_row(raw)})
        except (ValidationError, ValueError, TypeError) as exc:
            label = ' '.join(str(raw.get(key, {}).get('name', '')) for key in ('make', 'model', 'variant')
                if isinstance(raw, dict) and isinstance(raw.get(key), dict)).strip()
            row_results.append({'row_number': row_number, 'vehicle': label, 'action': 'error',
                'errors': [_catalogue_import_error(exc)]})
    if row_results:
        row_results.extend({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'not_checked',
            'errors': ['Fix invalid rows and preview the complete import again.']} for row in normalized)

    make_docs, model_docs, variant_docs = [], [], []
    ready_rows = []
    if not row_results:
        make_keys = sorted({row['make']['slug'].casefold() for row in normalized})
        existing_makes = await db.vehicle_makes.find({'slug_key': {'$in': make_keys}}, {'_id': 0}).to_list(500)
        make_by_key = {row['slug_key']: row for row in existing_makes}
        imported_makes = {}
        model_keys = set()
        for row in normalized:
            slug_key = row['make']['slug'].casefold()
            current = make_by_key.get(slug_key) or imported_makes.get(slug_key)
            if current:
                if current.get('status') != 'active' or current.get('name', '').casefold() != row['make']['name'].casefold():
                    row_results.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'error',
                        'errors': ['The make slug already exists with a different or inactive record.']})
                    continue
                if not set(row['model']['vehicle_types']).issubset(current.get('vehicle_types', [])):
                    row_results.append({'row_number':row['row_number'],'vehicle':_vehicle_import_label(row),
                        'action':'error','errors':['Add the vehicle type to the existing make before importing.']})
                    continue
                row['make_id'] = current['id']
            else:
                current = document(**row['make'], slug_key=slug_key, created_by=user['id'], catalogue_only=False)
                imported_makes[slug_key] = current
                make_docs.append(current)
                row['make_id'] = current['id']
            row['model_key'] = _key(row['make_id'], row['model']['slug'])
            model_keys.add(row['model_key'])

        existing_models = await db.vehicle_models.find({'dedupe_key': {'$in': sorted(model_keys)}}, {'_id': 0}).to_list(500) if model_keys else []
        model_by_key = {row['dedupe_key']: row for row in existing_models}
        imported_models = {}
        for row in normalized:
            if 'model_key' not in row:
                continue
            current = model_by_key.get(row['model_key']) or imported_models.get(row['model_key'])
            if current:
                if current.get('status') != 'active' or current.get('name', '').casefold() != row['model']['name'].casefold():
                    row_results.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'error',
                        'errors': ['The model slug already exists with a different or inactive record.']})
                    continue
                if current.get('vehicle_types') and not set(row['model']['vehicle_types']).issubset(current['vehicle_types']):
                    row_results.append({'row_number':row['row_number'],'vehicle':_vehicle_import_label(row),
                        'action':'error','errors':['Model classification differs. Review the existing model first.']})
                    continue
                row['model_id'] = current['id']
            else:
                current = document(**row['model'], make_id=row['make_id'], slug_key=row['model']['slug'].casefold(),
                    dedupe_key=row['model_key'], created_by=user['id'])
                imported_models[row['model_key']] = current
                model_docs.append(current)
                row['model_id'] = current['id']
            variant = row['variant']
            row['variant_key'] = _key(row['model_id'], variant['generation'], variant['name'],
                str(variant['model_year_start']), str(variant['model_year_end']), variant['market'], variant['engine_code'])

        variant_keys = sorted({row['variant_key'] for row in normalized if 'variant_key' in row})
        existing_variants = await db.vehicle_variants.find({'dedupe_key': {'$in': variant_keys}}, {'_id': 0}).to_list(500) if variant_keys else []
        variant_by_key = {row['dedupe_key']: row for row in existing_variants}
        provider_keys = sorted({key for row in normalized if 'variant_key' in row
            for key in variant_provider_id_keys(row['variant']['provider_ids'])})
        provider_owners = await db.vehicle_variants.find({'provider_id_keys': {'$in': provider_keys}},
            {'_id': 0, 'id': 1, 'dedupe_key': 1, 'provider_id_keys': 1}).to_list(500) if provider_keys else []
        owner_by_provider = {key: row for row in provider_owners for key in row.get('provider_id_keys', [])}
        seen_variants, seen_provider_ids = set(), set()
        for row in normalized:
            if 'variant_key' not in row:
                continue
            existing = variant_by_key.get(row['variant_key'])
            conflict = next((key for key in variant_provider_id_keys(row['variant']['provider_ids'])
                if key in owner_by_provider and owner_by_provider[key].get('dedupe_key') != row['variant_key']), None)
            provider_conflict = next((key for key in variant_provider_id_keys(row['variant']['provider_ids'])
                if key in seen_provider_ids), None)
            if conflict or provider_conflict:
                key = conflict or provider_conflict
                row_results.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'error',
                    'errors': [f'External provider ID {key} is already assigned to another variant in this catalogue import.']})
                continue
            if row['variant_key'] in seen_variants:
                row_results.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'error',
                    'errors': ['This variant appears more than once in the import.']})
                continue
            seen_variants.add(row['variant_key'])
            seen_provider_ids.update(variant_provider_id_keys(row['variant']['provider_ids']))
            if existing:
                if existing.get('status') != 'active':
                    row_results.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row), 'action': 'error',
                        'errors': ['This variant exists as inactive or archived. Review it in the catalogue before importing.']})
                    continue
                ready_rows.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row),
                    'action': 'already_exists', 'record_id': existing['id']})
                continue
            variant = {**row['variant'], 'model_id': row['model_id']}
            variant['dedupe_key'] = row['variant_key']
            keys = variant_provider_id_keys(variant['provider_ids'])
            variant['verified_by'] = None
            if keys:
                variant['provider_id_keys'] = keys
            doc = document(**variant, created_by=user['id'])
            variant_docs.append(doc)
            ready_rows.append({'row_number': row['row_number'], 'vehicle': _vehicle_import_label(row),
                'action': 'create', 'record_id': doc['id']})

    all_rows = sorted([*row_results, *ready_rows], key=lambda row: row['row_number'])
    has_errors = any(row['action'] == 'error' for row in all_rows)
    summary = {
        'rows': len(body.rows), 'makes_to_create': len(make_docs), 'models_to_create': len(model_docs),
        'variants_to_create': len(variant_docs),
        'variants_already_present': sum(row['action'] == 'already_exists' for row in all_rows),
        'errors': sum(row['action'] == 'error' for row in all_rows), 'ready': not has_errors,
    }
    expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=20)
    preview = document(created_by=user['id'], state='preview', expires_at=expires_at, ready=not has_errors,
        summary=summary, rows=all_rows, make_docs=make_docs, model_docs=model_docs, variant_docs=variant_docs)
    await db.vehicle_catalog_imports.insert_one(preview.copy())
    return {'preview_id': preview['id'], 'expires_at': expires_at.isoformat(), 'summary': summary, 'rows': all_rows}


@router.post('/vehicle-import/commit')
async def commit_vehicle_import(body: VehicleImportCommitRequest, user=Depends(current_user)):
    await _access(user, True)
    preview = await db.vehicle_catalog_imports.find_one({'id': body.preview_id, 'created_by': user['id']}, {'_id': 0})
    if not preview:
        fail(404, 'IMPORT_PREVIEW_NOT_FOUND', 'Import preview not found or no longer available.')
    if preview.get('state') == 'committed':
        return preview.get('result', {})
    if preview.get('expires_at') <= datetime.now(timezone.utc).replace(tzinfo=None):
        fail(410, 'IMPORT_PREVIEW_EXPIRED', 'Import preview expired. Create a new preview.')
    if not preview.get('ready'):
        fail(422, 'IMPORT_HAS_ERRORS', 'Resolve all import validation errors and preview the file again.')

    async def commit(session):
        current = await db.vehicle_catalog_imports.find_one({'id': body.preview_id, 'created_by': user['id']}, {'_id': 0}, session=session)
        if not current:
            fail(404, 'IMPORT_PREVIEW_NOT_FOUND', 'Import preview not found or no longer available.')
        if current.get('state') == 'committed':
            return current.get('result', {})
        if current.get('state') != 'preview' or current.get('expires_at') <= datetime.now(timezone.utc).replace(tzinfo=None):
            fail(409, 'IMPORT_PREVIEW_EXPIRED', 'Import preview is no longer available. Create a new preview.')
        if not current.get('ready'):
            fail(422, 'IMPORT_HAS_ERRORS', 'Resolve all import validation errors and preview the file again.')

        for collection, docs, field in (
            ('vehicle_makes', current['make_docs'], 'slug_key'),
            ('vehicle_models', current['model_docs'], 'dedupe_key'),
            ('vehicle_variants', current['variant_docs'], 'dedupe_key'),
        ):
            values = [row[field] for row in docs]
            if values and await db[collection].find_one({field: {'$in': values}}, {'_id': 0, 'id': 1}, session=session):
                fail(409, 'IMPORT_PREVIEW_STALE', 'Catalogue data changed after preview. Create a new preview.')
        provider_keys = [key for row in current['variant_docs'] for key in row.get('provider_id_keys', [])]
        if provider_keys and await db.vehicle_variants.find_one({'provider_id_keys': {'$in': provider_keys}},
                {'_id': 0, 'id': 1}, session=session):
            fail(409, 'IMPORT_PREVIEW_STALE', 'External provider IDs changed after preview. Create a new preview.')

        for collection, docs, entity_type in (
            ('vehicle_makes', current['make_docs'], 'make'),
            ('vehicle_models', current['model_docs'], 'model'),
            ('vehicle_variants', current['variant_docs'], 'variant'),
        ):
            if docs:
                await db[collection].insert_many(docs, ordered=True, session=session)
                for row in docs:
                    await _history(entity_type, row['id'], user['id'], 'imported', after=row, session=session)
        result = {'import_id': current['id'], 'summary': current['summary'], 'rows': current['rows']}
        await db.vehicle_catalog_imports.update_one({'id': current['id'], 'state': 'preview'},
            {'$set': {'state': 'committed', 'committed_at': now(), 'result': result}}, session=session)
        await audit(user, 'tuning.vehicle_catalog_imported', 'vehicle_catalog_import', current['id'],
            after=current['summary'], session=session)
        return result

    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'A transaction-capable database is required for catalogue imports.')
    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError:
        fail(409, 'IMPORT_PREVIEW_STALE', 'Catalogue data changed after preview. Create a new preview.')




@router.get('/vehicle-makes', response_model=list[Result])
async def vehicle_makes(q: str = '', include_archived: bool = False, user=Depends(current_user)):
    await _access(user)
    query = {} if include_archived else {'status': {'$ne': 'archived'}}
    if q:
        rx = {'$regex': re.escape(q[:100]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'aliases': rx}, {'slug': rx}]
    return await _all('vehicle_makes', query)


@router.post('/vehicle-makes', response_model=Result)
async def create_make(body: Make, user=Depends(current_user)):
    await _access(user, True)
    data = body.model_dump(exclude={'record_version'})
    key = data['slug'].casefold()
    await _unique('vehicle_makes', 'slug_key', key, code='DUPLICATE_MAKE', message='A vehicle make with this slug already exists.')
    data['slug_key'] = key
    row = document(**data, created_by=user['id'], catalogue_only=False)
    await db.vehicle_makes.insert_one(row.copy())
    await _history('make', row['id'], user['id'], 'created', after=row)
    await audit(user, 'tuning.vehicle_make_created', 'vehicle_make', row['id'], after={'slug': row['slug']})
    return row


@router.put('/vehicle-makes/{record_id}', response_model=Result)
async def update_make(record_id: str, body: Make, user=Depends(current_user)):
    await _access(user, True)
    old = await db.vehicle_makes.find_one({'id': record_id}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Vehicle make not found.')
    if body.record_version != old.get('record_version', 1):
        fail(409, 'VERSION_CONFLICT', 'Vehicle make changed. Reload before saving.')
    data = body.model_dump(exclude={'record_version'})
    key = data['slug'].casefold()
    await _unique('vehicle_makes', 'slug_key', key, record_id, 'DUPLICATE_MAKE', 'A vehicle make with this slug already exists.')
    data['slug_key'] = key
    result = await db.vehicle_makes.update_one({'id': record_id, 'record_version': body.record_version},
        {'$set': {**data, 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Vehicle make changed. Reload before saving.')
    row = await db.vehicle_makes.find_one({'id': record_id}, {'_id': 0})
    await _history('make', record_id, user['id'], 'updated', old, row)
    await audit(user, 'tuning.vehicle_make_updated', 'vehicle_make', record_id, before={'slug': old['slug']}, after={'slug': row['slug']})
    return row


@router.get('/vehicle-models', response_model=list[Result])
async def vehicle_models(make_id: str = '', q: str = '', include_archived: bool = False, user=Depends(current_user)):
    await _access(user)
    query: dict = {}
    if make_id:
        query['make_id'] = make_id
    if not include_archived:
        query['status'] = {'$ne': 'archived'}
    if q:
        rx = {'$regex': re.escape(q[:100]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'aliases': rx}, {'slug': rx}]
    return await _all('vehicle_models', query)


@router.post('/vehicle-models', response_model=Result)
async def create_model(body: Model, user=Depends(current_user)):
    await _access(user, True)
    make = await db.vehicle_makes.find_one({'id': body.make_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'vehicle_types': 1})
    if not make:
        fail(422, 'INVALID_MAKE', 'Select an available vehicle make.')
    data = body.model_dump(exclude={'record_version'})
    try:
        data['vehicle_types'] = model_categories(make, data)
    except ValueError as exc:
        fail(422, 'MODEL_CATEGORY', str(exc))
    data.update(slug_key=data['slug'].casefold(), dedupe_key=_key(body.make_id, body.slug))
    await _unique('vehicle_models', 'dedupe_key', data['dedupe_key'], code='DUPLICATE_MODEL', message='This model already exists for the selected make.')
    row = document(**data, created_by=user['id'])
    await db.vehicle_models.insert_one(row.copy())
    await _history('model', row['id'], user['id'], 'created', after=row)
    await audit(user, 'tuning.vehicle_model_created', 'vehicle_model', row['id'], after={'make_id': row['make_id'], 'slug': row['slug']})
    return row


@router.put('/vehicle-models/{record_id}', response_model=Result)
async def update_model(record_id: str, body: Model, user=Depends(current_user)):
    await _access(user, True)
    old = await db.vehicle_models.find_one({'id': record_id}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Vehicle model not found.')
    if body.record_version != old.get('record_version', 1):
        fail(409, 'VERSION_CONFLICT', 'Vehicle model changed. Reload before saving.')
    make = await db.vehicle_makes.find_one({'id': body.make_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'vehicle_types': 1})
    if not make:
        fail(422, 'INVALID_MAKE', 'Select an available vehicle make.')
    data = body.model_dump(exclude={'record_version'})
    if 'vehicle_types' not in body.model_fields_set and old.get('vehicle_types'):
        data['vehicle_types'] = old['vehicle_types']
    try:
        data['vehicle_types'] = model_categories(make, data)
    except ValueError as exc:
        fail(422, 'MODEL_CATEGORY', str(exc))
    data.update(slug_key=data['slug'].casefold(), dedupe_key=_key(body.make_id, body.slug))
    await _unique('vehicle_models', 'dedupe_key', data['dedupe_key'], record_id, 'DUPLICATE_MODEL', 'This model already exists for the selected make.')
    result = await db.vehicle_models.update_one({'id': record_id, 'record_version': body.record_version},
        {'$set': {**data, 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Vehicle model changed. Reload before saving.')
    row = await db.vehicle_models.find_one({'id': record_id}, {'_id': 0})
    await _history('model', record_id, user['id'], 'updated', old, row)
    await audit(user, 'tuning.vehicle_model_updated', 'vehicle_model', record_id)
    return row


@router.get('/vehicle-variants', response_model=list[Result])
async def vehicle_variants(model_id: str = '', q: str = '', include_archived: bool = False, user=Depends(current_user)):
    await _access(user)
    query: dict = {}
    if model_id:
        query['model_id'] = model_id
    if not include_archived:
        query['status'] = {'$ne': 'archived'}
    if q:
        rx = {'$regex': re.escape(q[:100]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'generation': rx}, {'engine_code': rx}]
    return await _all('vehicle_variants', query)


@router.post('/vehicle-variants', response_model=Result)
async def create_variant(body: Variant, user=Depends(current_user)):
    await _access(user, True)
    if not await db.vehicle_models.find_one({'id': body.model_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_MODEL', 'Select an available vehicle model.')
    data = body.model_dump(exclude={'record_version'})
    data['dedupe_key'] = _key(body.model_id, body.generation, body.name, str(body.model_year_start), str(body.model_year_end), body.market, body.engine_code)
    await _unique('vehicle_variants', 'dedupe_key', data['dedupe_key'], code='DUPLICATE_VARIANT', message='This vehicle variant already exists.')
    provider_keys=variant_provider_id_keys(body.provider_ids)
    await _check_variant_provider_ids(body.provider_ids)
    if provider_keys:data['provider_id_keys']=provider_keys
    data['verified_by']=user['id'] if body.verification_state=='confirmed' else None
    row = document(**data, created_by=user['id'])
    try:await db.vehicle_variants.insert_one(row.copy())
    except DuplicateKeyError as exc:_raise_variant_duplicate(exc)
    await _history('variant', row['id'], user['id'], 'created', after=row)
    await audit(user, 'tuning.vehicle_variant_created', 'vehicle_variant', row['id'], after={'model_id': row['model_id'], 'engine_code': row['engine_code']})
    return row


@router.put('/vehicle-variants/{record_id}', response_model=Result)
async def update_variant(record_id: str, body: Variant, user=Depends(current_user)):
    await _access(user, True)
    old = await db.vehicle_variants.find_one({'id': record_id}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Vehicle variant not found.')
    if body.record_version != old.get('record_version', 1):
        fail(409, 'VERSION_CONFLICT', 'Vehicle variant changed. Reload before saving.')
    if not await db.vehicle_models.find_one({'id': body.model_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_MODEL', 'Select an available vehicle model.')
    data = body.model_dump(exclude={'record_version'})
    data['dedupe_key'] = _key(body.model_id, body.generation, body.name, str(body.model_year_start), str(body.model_year_end), body.market, body.engine_code)
    await _unique('vehicle_variants', 'dedupe_key', data['dedupe_key'], record_id, 'DUPLICATE_VARIANT', 'This vehicle variant already exists.')
    provider_keys=variant_provider_id_keys(body.provider_ids)
    await _check_variant_provider_ids(body.provider_ids,record_id)
    if provider_keys:data['provider_id_keys']=provider_keys
    data['verified_by']=user['id'] if body.verification_state=='confirmed' else None
    update={'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}}
    if not provider_keys:update['$unset']={'provider_id_keys':''}
    try:result = await db.vehicle_variants.update_one({'id': record_id, 'record_version': body.record_version},update)
    except DuplicateKeyError as exc:_raise_variant_duplicate(exc)
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Vehicle variant changed. Reload before saving.')
    row = await db.vehicle_variants.find_one({'id': record_id}, {'_id': 0})
    await _history('variant', record_id, user['id'], 'updated', old, row)
    await audit(user, 'tuning.vehicle_variant_updated', 'vehicle_variant', record_id)
    return row


async def _write_merge_record(collection: str, entity_type: str, old: dict, changes: dict,
        actor_id: str, session, unset: list[str] | None = None) -> dict:
    stamp = now()
    update = {'$set': {**changes, 'updated_at': stamp}, '$inc': {'record_version': 1}}
    if unset:
        update['$unset'] = {field: '' for field in unset}
    result = await db[collection].update_one(
        {'id': old['id'], 'record_version': old.get('record_version', 1)}, update, session=session)
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'A catalogue record changed during this merge. Reload and retry.')
    after = {**old, **changes, 'record_version': old.get('record_version', 1) + 1, 'updated_at': stamp}
    for field in unset or []:
        after.pop(field, None)
    await _history(entity_type, old['id'], actor_id, 'merged' if changes.get('merged_into') else 'merge_updated',
        before=old, after=after, session=session)
    return after


async def _move_model_variants(source_model_id: str, target_model_id: str, actor_id: str, session) -> int:
    source_rows = await db.vehicle_variants.find({'model_id': source_model_id, 'status': {'$ne': 'archived'}},
        {'_id': 0}, session=session).to_list(501)
    target_rows = await db.vehicle_variants.find({'model_id': target_model_id},
        {'_id': 0, 'id': 1, 'dedupe_key': 1}, session=session).to_list(501)
    if len(source_rows) > 500 or len(target_rows) > 500:
        fail(409, 'MERGE_TOO_LARGE', 'This hierarchy has more than 500 variants. Merge smaller sections first.')
    keys = {row.get('dedupe_key') for row in target_rows if row.get('dedupe_key')}
    planned = []
    for row in source_rows:
        key = variant_dedupe_key(row, target_model_id)
        if key in keys:
            fail(409, 'MERGE_VARIANT_CONFLICT', 'A variant with the same fitment identity already exists under the target model.')
        keys.add(key)
        planned.append((row, key))
    for row, key in planned:
        await _write_merge_record('vehicle_variants', 'variant', row,
            {'model_id': target_model_id, 'dedupe_key': key}, actor_id, session)
    return len(planned)


@router.post('/vehicle-merge', response_model=Result)
async def merge_vehicle_record(body: VehicleMergeRequest, user=Depends(current_user)):
    """Merge duplicate catalogue identities without rewriting customer order snapshots."""
    await _access(user, True)
    if body.source_id == body.target_id:
        fail(422, 'INVALID_MERGE', 'Choose two different catalogue records.')
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Catalogue merges require a transaction-capable database.')
    collection_by_entity = {'make': 'vehicle_makes', 'model': 'vehicle_models', 'variant': 'vehicle_variants'}

    async def commit(session):
        collection = collection_by_entity[body.entity]
        source = await db[collection].find_one({'id': body.source_id}, {'_id': 0}, session=session)
        target = await db[collection].find_one({'id': body.target_id}, {'_id': 0}, session=session)
        if not source or not target:
            fail(404, 'NOT_FOUND', 'A source or target catalogue record was not found.')
        if source.get('status') == 'archived' or target.get('status') == 'archived':
            fail(409, 'INVALID_MERGE_STATE', 'Only non-archived records can be merged.')
        if source.get('record_version', 1) != body.source_version or target.get('record_version', 1) != body.target_version:
            fail(409, 'VERSION_CONFLICT', 'A catalogue record changed. Reload before merging.')
        moved_models = 0
        moved_variants = 0
        moved_control_units = 0
        moved_rules = 0

        if body.entity == 'make':
            source_models = await db.vehicle_models.find({'make_id': source['id'], 'status': {'$ne': 'archived'}},
                {'_id': 0}, session=session).to_list(501)
            target_models = await db.vehicle_models.find({'make_id': target['id']},
                {'_id': 0}, session=session).to_list(501)
            if len(source_models) > 500 or len(target_models) > 500:
                fail(409, 'MERGE_TOO_LARGE', 'This make has more than 500 models. Merge smaller sections first.')
            target_by_slug = {row.get('slug_key') or row.get('slug', '').casefold(): row
                for row in target_models if row.get('status') != 'archived'}
            archived_target_slugs = {row.get('slug_key') or row.get('slug', '').casefold()
                for row in target_models if row.get('status') == 'archived'}
            for model in source_models:
                model_slug_key = model.get('slug_key') or model.get('slug', '').casefold()
                matching = target_by_slug.get(model_slug_key)
                if not matching and model_slug_key in archived_target_slugs:
                    fail(409, 'MERGE_ARCHIVED_MODEL_CONFLICT', 'An archived model already uses this slug under the target make.')
                if matching:
                    moved_variants += await _move_model_variants(model['id'], matching['id'], user['id'], session)
                    aliases = merge_aliases(matching.get('name', ''), matching.get('aliases', []),
                        model.get('name', ''), model.get('slug', ''), model.get('aliases', []))
                    await _write_merge_record('vehicle_models', 'model', matching,
                        {'aliases': aliases}, user['id'], session)
                    await _write_merge_record('vehicle_models', 'model', model,
                        {'status': 'archived', 'merged_into': matching['id']}, user['id'], session)
                    moved_models += 1
                else:
                    new_key = _key(target['id'], model.get('slug'))
                    await _write_merge_record('vehicle_models', 'model', model,
                        {'make_id': target['id'], 'dedupe_key': new_key}, user['id'], session)
                    moved_models += 1
            aliases = merge_aliases(target.get('name', ''), target.get('aliases', []),
                source.get('name', ''), source.get('slug', ''), source.get('aliases', []))
            vehicle_types = list(dict.fromkeys([*(target.get('vehicle_types') or []), *(source.get('vehicle_types') or [])]))
            if len(vehicle_types) > 8:
                fail(409, 'MERGE_VEHICLE_TYPE_LIMIT', 'This merge would exceed the eight-vehicle-type limit.')
            await _write_merge_record('vehicle_makes', 'make', target,
                {'aliases': aliases, 'vehicle_types': vehicle_types}, user['id'], session)
            await _write_merge_record('vehicle_makes', 'make', source,
                {'status': 'archived', 'merged_into': target['id']}, user['id'], session)

        elif body.entity == 'model':
            if source.get('make_id') != target.get('make_id'):
                fail(409, 'MERGE_PARENT_MISMATCH', 'Models can only be merged within the same vehicle make.')
            moved_variants = await _move_model_variants(source['id'], target['id'], user['id'], session)
            aliases = merge_aliases(target.get('name', ''), target.get('aliases', []),
                source.get('name', ''), source.get('slug', ''), source.get('aliases', []))
            await _write_merge_record('vehicle_models', 'model', target, {'aliases': aliases}, user['id'], session)
            await _write_merge_record('vehicle_models', 'model', source,
                {'status': 'archived', 'merged_into': target['id']}, user['id'], session)

        else:
            if variant_identity_key(source) != variant_identity_key(target):
                fail(409, 'MERGE_VARIANT_IDENTITY_MISMATCH', 'Variants must have the same generation, engine, market and model-year identity before they can be merged.')
            if source.get('model_id') != target.get('model_id'):
                source_model = await db.vehicle_models.find_one({'id': source.get('model_id')},
                    {'_id': 0, 'name': 1, 'slug': 1, 'aliases': 1}, session=session)
                target_model = await db.vehicle_models.find_one({'id': target.get('model_id')},
                    {'_id': 0, 'name': 1, 'slug': 1, 'aliases': 1}, session=session)
                source_model_keys = {_normalized_vehicle_name(value) for value in
                    ([source_model.get('name', ''), source_model.get('slug', '')] + (source_model.get('aliases') or [])) if value} if source_model else set()
                target_model_keys = {_normalized_vehicle_name(value) for value in
                    ([target_model.get('name', ''), target_model.get('slug', '')] + (target_model.get('aliases') or [])) if value} if target_model else set()
                if not source_model or not target_model or not source_model_keys.intersection(target_model_keys):
                    fail(409, 'MERGE_PARENT_MISMATCH', 'Variants in different models can only be merged when the model names or aliases match.')
            merged_provider_ids = {str(k).casefold(): str(v).strip() for k, v in (target.get('provider_ids') or {}).items()}
            for provider, external_id in (source.get('provider_ids') or {}).items():
                provider_key = str(provider).casefold()
                value = str(external_id).strip()
                existing = merged_provider_ids.get(provider_key)
                if existing and existing.casefold() != value.casefold():
                    fail(409, 'MERGE_PROVIDER_ID_CONFLICT', 'The variants have different external IDs for the same provider.')
                merged_provider_ids[provider_key] = existing or value
            source_units = await db.vehicle_control_units.find({'variant_id': source['id']},
                {'_id': 0}, session=session).to_list(501)
            target_units = await db.vehicle_control_units.find({'variant_id': target['id']},
                {'_id': 0, 'id': 1, 'dedupe_key': 1}, session=session).to_list(501)
            source_rules = await db.file_service_compatibility.find({'variant_id': source['id']},
                {'_id': 0}, session=session).to_list(501)
            target_rules = await db.file_service_compatibility.find({'variant_id': target['id']},
                {'_id': 0, 'id': 1, 'rule_key': 1}, session=session).to_list(501)
            if max(len(source_units), len(target_units), len(source_rules), len(target_rules)) > 500:
                fail(409, 'MERGE_TOO_LARGE', 'This variant has more than 500 control units or rules. Resolve it in smaller sections first.')
            unit_keys = {row.get('dedupe_key') for row in target_units if row.get('dedupe_key')}
            for unit in source_units:
                key = control_unit_dedupe_key(unit, target['id'])
                if key in unit_keys:
                    fail(409, 'MERGE_CONTROL_UNIT_CONFLICT', 'A matching control unit exists on the target variant. Resolve the unit records before merging.')
                unit_keys.add(key)
            rule_keys = {row.get('rule_key') for row in target_rules if row.get('rule_key')}
            for rule in source_rules:
                key = compatibility_rule_key(rule, target['id'])
                if key in rule_keys:
                    fail(409, 'MERGE_COMPATIBILITY_CONFLICT', 'Both variants have a rule for the same service and control-unit scope. Resolve the evidence before merging.')
                rule_keys.add(key)
            merged_keys = variant_provider_id_keys(merged_provider_ids)
            target_changes = {'provider_ids': merged_provider_ids}
            target_unset = ['provider_id_keys'] if not merged_keys else None
            if merged_keys:
                target_changes['provider_id_keys'] = merged_keys
            await _write_merge_record('vehicle_variants', 'variant', source,
                {'status': 'archived', 'merged_into': target['id']}, user['id'], session,
                unset=['provider_id_keys'])
            await _write_merge_record('vehicle_variants', 'variant', target,
                target_changes, user['id'], session, unset=target_unset)
            for unit in source_units:
                await _write_merge_record('vehicle_control_units', 'control_unit', unit,
                    {'variant_id': target['id'], 'dedupe_key': control_unit_dedupe_key(unit, target['id'])},
                    user['id'], session)
                moved_control_units += 1
            for rule in source_rules:
                await _write_merge_record('file_service_compatibility', 'compatibility_rule', rule,
                    {'variant_id': target['id'], 'rule_key': compatibility_rule_key(rule, target['id'])},
                    user['id'], session)
                moved_rules += 1

        await audit(user, 'tuning.vehicle_catalog_merged', f'vehicle_{body.entity}', source['id'],
            before={'source_id': source['id'], 'source_version': body.source_version},
            after={'target_id': target['id'], 'entity': body.entity, 'models_moved': moved_models,
                'variants_moved': moved_variants, 'control_units_moved': moved_control_units, 'rules_moved': moved_rules},
            session=session)
        return {'entity': body.entity, 'source_id': source['id'], 'target_id': target['id'],
            'models_moved': moved_models, 'variants_moved': moved_variants,
            'control_units_moved': moved_control_units, 'rules_moved': moved_rules,
            'historical_order_ids_preserved': True}

    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError as exc:
        if body.entity == 'variant':
            _raise_variant_duplicate(exc)
        fail(409, 'MERGE_CONFLICT', 'A duplicate catalogue key prevented the merge. Review conflicting records and retry.')


@router.get('/control-units', response_model=list[Result])
async def control_units(variant_id: str = '', include_archived: bool = False, user=Depends(current_user)):
    await _access(user)
    query: dict = {}
    if variant_id:
        query['variant_id'] = variant_id
    if not include_archived:
        query['status'] = {'$ne': 'archived'}
    return await _all('vehicle_control_units', query, sort='manufacturer')


@router.post('/control-units', response_model=Result)
async def create_control_unit(body: ControlUnit, user=Depends(current_user)):
    await _access(user, True)
    if not await db.vehicle_variants.find_one({'id': body.variant_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_VARIANT', 'Select an available vehicle variant.')
    data = body.model_dump(exclude={'record_version'})
    data['dedupe_key'] = _key(body.variant_id, body.unit_type, body.manufacturer, body.model,
        'hw', *sorted(body.hardware_ids), 'sw', *sorted(body.software_ids), 'cal', *sorted(body.calibration_ids))
    await _unique('vehicle_control_units', 'dedupe_key', data['dedupe_key'], code='DUPLICATE_CONTROL_UNIT', message='This control unit already exists for the selected variant.')
    row = document(**data, created_by=user['id'])
    await db.vehicle_control_units.insert_one(row.copy())
    await _history('control_unit', row['id'], user['id'], 'created', after=row)
    await audit(user, 'tuning.control_unit_created', 'vehicle_control_unit', row['id'], after={'variant_id': row['variant_id'], 'unit_type': row['unit_type']})
    return row


@router.put('/control-units/{record_id}', response_model=Result)
async def update_control_unit(record_id: str, body: ControlUnit, user=Depends(current_user)):
    await _access(user, True)
    old = await db.vehicle_control_units.find_one({'id': record_id}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Control unit not found.')
    if body.record_version != old.get('record_version', 1):
        fail(409, 'VERSION_CONFLICT', 'Control unit changed. Reload before saving.')
    if not await db.vehicle_variants.find_one({'id': body.variant_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_VARIANT', 'Select an available vehicle variant.')
    data = body.model_dump(exclude={'record_version'})
    data['dedupe_key'] = _key(body.variant_id, body.unit_type, body.manufacturer, body.model,
        'hw', *sorted(body.hardware_ids), 'sw', *sorted(body.software_ids), 'cal', *sorted(body.calibration_ids))
    await _unique('vehicle_control_units', 'dedupe_key', data['dedupe_key'], record_id, 'DUPLICATE_CONTROL_UNIT', 'This control unit already exists for the selected variant.')
    result = await db.vehicle_control_units.update_one({'id': record_id, 'record_version': body.record_version},
        {'$set': {**data, 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Control unit changed. Reload before saving.')
    row = await db.vehicle_control_units.find_one({'id': record_id}, {'_id': 0})
    await _history('control_unit', record_id, user['id'], 'updated', old, row)
    await audit(user, 'tuning.control_unit_updated', 'vehicle_control_unit', record_id)
    return row


@router.get('/compatibility-rules', response_model=list[Result])
async def compatibility_rules(service_id: str = '', variant_id: str = '', user=Depends(current_user)):
    await _access(user)
    query: dict = {}
    if service_id:
        query['service_id'] = service_id
    if variant_id:
        query['variant_id'] = variant_id
    return await db.file_service_compatibility.find(query, {'_id': 0}).sort([('service_id', 1), ('variant_id', 1)]).limit(1000).to_list(1000)


async def _validate_rule(body: CompatibilityRule):
    service = await db.file_services.find_one({'id': body.service_id}, {'_id': 0, 'id': 1, 'status': 1})
    if not service or service.get('status') == 'archived':
        fail(422, 'INVALID_SERVICE', 'Select a current file service.')
    if not await db.vehicle_variants.find_one({'id': body.variant_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_VARIANT', 'Select a current vehicle variant.')
    if body.control_unit_id and not await db.vehicle_control_units.find_one(
        {'id': body.control_unit_id, 'variant_id': body.variant_id, 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_CONTROL_UNIT', 'The control unit must belong to the selected vehicle variant.')
    if body.state == 'confirmed':
        if not await db.vehicle_variants.find_one({'id':body.variant_id,'status':'active','verification_state':'confirmed'}, {'_id':1}):
            fail(422, 'VARIANT_UNVERIFIED', 'Verify the vehicle variant before confirming compatibility.')
        lawful = await db.launch_approvals.find_one({'gate': 'lawful_catalog', 'status': 'approved',
            'evidence_reference': {'$type': 'string', '$ne': ''}}, {'_id': 0, 'gate': 1})
        if not lawful:
            fail(409, 'LAWFUL_CATALOG_APPROVAL_REQUIRED', 'A documented lawful-catalogue approval is required before confirming fitment.')
        if body.control_unit_id and not await db.vehicle_control_units.find_one(
            {'id': body.control_unit_id, 'variant_id': body.variant_id, 'verification_state': 'confirmed', 'status': {'$ne': 'archived'}}, {'_id': 0, 'id': 1}):
            fail(422, 'CONTROL_UNIT_UNVERIFIED', 'Confirm the control-unit evidence before confirming fitment.')


def _rule_key(body: CompatibilityRule) -> str:
    return _key(body.service_id, body.variant_id, body.control_unit_id or '*')


@router.post('/compatibility-rules', response_model=Result)
async def create_compatibility_rule(body: CompatibilityRule, user=Depends(current_user)):
    await _access(user, True)
    await _validate_rule(body)
    key = _rule_key(body)
    if await db.file_service_compatibility.find_one({'rule_key': key}, {'_id': 0, 'id': 1}):
        fail(409, 'DUPLICATE_COMPATIBILITY', 'A rule already exists for this service and vehicle/control unit.')
    data = body.model_dump(exclude={'record_version'})
    row = document(**data, rule_key=key, reviewed_by=user['id'] if body.state != 'needs_review' else None,
        created_by=user['id'])
    await db.file_service_compatibility.insert_one(row.copy())
    await _history('compatibility', row['id'], user['id'], 'created', after=row)
    await audit(user, 'tuning.compatibility_created', 'compatibility_rule', row['id'], after={'state': row['state'], 'service_id': row['service_id'], 'variant_id': row['variant_id']})
    return row


@router.put('/compatibility-rules/{record_id}', response_model=Result)
async def update_compatibility_rule(record_id: str, body: CompatibilityRule, user=Depends(current_user)):
    await _access(user, True)
    old = await db.file_service_compatibility.find_one({'id': record_id}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Compatibility rule not found.')
    if body.record_version != old.get('record_version', 1):
        fail(409, 'VERSION_CONFLICT', 'Compatibility rule changed. Reload before saving.')
    await _validate_rule(body)
    key = _rule_key(body)
    if await db.file_service_compatibility.find_one({'rule_key': key, 'id': {'$ne': record_id}}, {'_id': 0, 'id': 1}):
        fail(409, 'DUPLICATE_COMPATIBILITY', 'A rule already exists for this service and vehicle/control unit.')
    data = body.model_dump(exclude={'record_version'})
    data.update(rule_key=key, reviewed_by=user['id'] if body.state != 'needs_review' else None)
    result = await db.file_service_compatibility.update_one({'id': record_id, 'record_version': body.record_version},
        {'$set': {**data, 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Compatibility rule changed. Reload before saving.')
    row = await db.file_service_compatibility.find_one({'id': record_id}, {'_id': 0})
    await _history('compatibility', record_id, user['id'], 'updated', old, row)
    await audit(user, 'tuning.compatibility_updated', 'compatibility_rule', record_id, before={'state': old['state']}, after={'state': row['state']})
    return row


@router.get('/public/vehicle-makes', response_model=list[Result])
async def public_vehicle_makes(q: str = '', vehicle_type: VehicleType | None = None):
    query: dict = {'status': 'active'}
    if vehicle_type:
        query['vehicle_types'] = vehicle_type
    if q:
        rx = {'$regex': re.escape(q[:80]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'aliases': rx}]
    rows = await db.vehicle_makes.find(query, {'_id': 0, 'id': 1, 'name': 1, 'slug': 1, 'aliases': 1, 'vehicle_types': 1}).sort('name', 1).limit(200).to_list(200)
    return rows


@router.get('/public/vehicle-models', response_model=list[Result])
async def public_vehicle_models(make_id: str = '', q: str = '', vehicle_type: VehicleType | None = None):
    make_filter = {'status':'active'}
    if vehicle_type:
        make_filter['vehicle_types'] = vehicle_type
    query = {'status':'active'}
    if make_id:
        make = await db.vehicle_makes.find_one({**make_filter, 'id':make_id}, {'_id':0, 'vehicle_types':1})
        if not make:
            return []
        query['make_id'] = make_id
        if vehicle_type:
            if len(make.get('vehicle_types', [])) > 1:
                query['vehicle_types'] = vehicle_type
            else:
                query['$and'] = [{'$or':[{'vehicle_types':vehicle_type},{'vehicle_types':{'$exists':False}},{'vehicle_types':[]}]}]
    else:
        query['make_id'] = {'$in': await db.vehicle_makes.distinct('id', make_filter)}
        if vehicle_type:
            query['vehicle_types'] = vehicle_type
    if q:
        rx = {'$regex': re.escape(q[:80]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'aliases': rx}]
    return await db.vehicle_models.find(query, {'_id': 0, 'id': 1, 'make_id': 1, 'name': 1, 'slug': 1, 'aliases': 1}).sort('name', 1).limit(300).to_list(300)


@router.get('/public/vehicle-variants', response_model=list[Result])
async def public_vehicle_variants(model_id: str = '', q: str = ''):
    query = {'status':'active'}
    if model_id:
        model = await db.vehicle_models.find_one({'id':model_id,'status':'active'}, {'_id':0,'make_id':1})
        if not model or not await db.vehicle_makes.find_one({'id':model['make_id'],'status':'active'}, {'_id':1}):
            return []
        query['model_id'] = model_id
    else:
        active_makes = await db.vehicle_makes.distinct('id', {'status':'active'})
        query['model_id'] = {'$in':await db.vehicle_models.distinct('id', {'status':'active','make_id':{'$in':active_makes}})}
    if q:
        rx = {'$regex': re.escape(q[:80]), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'generation': rx}, {'engine_code': rx}]
    return await db.vehicle_variants.find(query, {'_id': 0, 'id': 1, 'model_id': 1, 'generation': 1, 'name': 1,
        'model_year_start': 1, 'model_year_end': 1, 'market': 1, 'fuel_type': 1, 'engine_code': 1,
        'transmission': 1, 'status': 1}).sort('name', 1).limit(500).to_list(500)


def public_control_unit_view(row):
    visible=dict(row)
    if not (visible.get('verification_state')=='confirmed' and visible.get('source_reference') and visible.get('verified_on')):
        for key in ('read_methods','write_methods','source_reference','verified_on'):
            visible.pop(key,None)
    return visible


@router.get('/public/control-units', response_model=list[Result])
async def public_control_units(variant_id: str = ''):
    variant_id = await canonical_vehicle_variant_id(variant_id)
    if not variant_id or not await db.vehicle_variants.find_one({'id': variant_id, 'status': 'active'}, {'_id': 0, 'id': 1}):
        return []
    variant = await db.vehicle_variants.find_one({'id': variant_id, 'status': 'active'}, {'_id': 0, 'model_id': 1})
    model = await db.vehicle_models.find_one({'id': variant.get('model_id') if variant else None, 'status': 'active'}, {'_id': 0, 'make_id': 1})
    if not model or not await db.vehicle_makes.find_one({'id': model.get('make_id'), 'status': 'active'}, {'_id': 0, 'id': 1}):
        return []
    rows=await db.vehicle_control_units.find({'variant_id': variant_id, 'status': 'active'},
        {'_id': 0, 'id': 1, 'variant_id': 1, 'unit_type': 1, 'manufacturer': 1, 'model': 1,
         'hardware_ids': 1, 'software_ids': 1, 'verification_state': 1, 'read_methods': 1, 'write_methods': 1,
         'source_reference': 1, 'verified_on': 1}).sort('unit_type', 1).limit(200).to_list(200)
    return [public_control_unit_view(row) for row in rows]


@router.get('/public/compatibility', response_model=Result)
async def public_compatibility(service_id: str, variant_id: str, control_unit_id: str | None = None):
    return await resolve_compatibility(service_id, variant_id, control_unit_id)


async def resolve_compatibility(service_id: str, variant_id: str, control_unit_id: str | None = None, session=None):
    return (await resolve_compatibility_batch([service_id], variant_id, control_unit_id, session=session))[service_id]


async def resolve_compatibility_batch(service_ids: list[str], variant_id: str, control_unit_id: str | None = None, session=None):
    return (await resolve_compatibility_matrix(service_ids, variant_id, [control_unit_id] if control_unit_id else [], session))[0]


class FitmentBatch(Input):
    variant_id: str = Field(min_length=1, max_length=100)
    service_ids: list[str] = Field(min_length=1, max_length=20)
    control_unit_ids: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def distinct_ids(self):
        for ids in (self.service_ids, self.control_unit_ids):
            if any(not value or len(value) > 100 for value in ids) or len(ids) != len(set(ids)):
                raise ValueError('Select distinct catalogue records.')
        return self


@router.post('/public/compatibility-batch', response_model=list[Result])
async def public_compatibility_batch(body: FitmentBatch):
    return await resolve_compatibility_matrix(body.service_ids, body.variant_id, body.control_unit_ids)


def report_matches_hierarchy(report, make, model):
    if not report:
        return True
    if report.get('vehicle_type'):
        try:
            if report['vehicle_type'] not in model_categories(make, model):
                return False
        except ValueError:
            return False
    for key, row in (('make', make), ('model', model)):
        value = report.get(key)
        if value and _normalized_vehicle_name(value) not in {
                _normalized_vehicle_name(item) for item in [row.get('name', ''), *row.get('aliases', [])]}:
            return False
    return True


async def resolve_compatibility_matrix(service_ids, variant_id, unit_ids, session=None, report=None):
    service_ids=list(dict.fromkeys(service_ids))
    if not service_ids:return [{}]
    variant_id = await canonical_vehicle_variant_id(variant_id, session=session)
    if not variant_id:
        fail(404, 'NOT_FOUND', 'Service or vehicle variant not found.')
    services=await db.file_services.find({'id':{'$in':service_ids},'status':'active'},
        {'_id':0,'id':1},session=session).to_list(len(service_ids))
    variant = await db.vehicle_variants.find_one({'id': variant_id, 'status': 'active'}, {'_id': 0, 'id': 1, 'model_id': 1, 'verification_state':1, 'verified_on':1, 'source_reference':1, 'confidence':1}, session=session)
    model = await db.vehicle_models.find_one({'id': variant.get('model_id') if variant else None, 'status': 'active'}, {'_id': 0, 'make_id': 1, 'name':1, 'aliases':1, 'vehicle_types':1}, session=session)
    make = await db.vehicle_makes.find_one({'id': model.get('make_id') if model else None, 'status': 'active'}, {'_id': 0, 'id': 1, 'name':1, 'aliases':1, 'vehicle_types':1}, session=session)
    if len(services)!=len(service_ids) or not variant or not model or not make:
        fail(404, 'NOT_FOUND', 'Service or vehicle variant not found.')
    if not report_matches_hierarchy(report, make, model):
        fail(409, 'FITMENT_REVIEW_REQUIRED', 'Check the reported vehicle type, make and model against the selected variant.')
    units = {}
    if unit_ids:
        found = await db.vehicle_control_units.find({'id':{'$in':unit_ids}, 'variant_id':variant_id, 'status':'active'},
            {'_id':0,'id':1,'verification_state':1,'source_reference':1,'verified_on':1},session=session).to_list(len(unit_ids))
        units = {unit['id']:unit for unit in found}
        if len(units)!=len(unit_ids):
            fail(404, 'NOT_FOUND', 'Control unit not found for this vehicle variant.')
    rule_query={'service_id':{'$in':service_ids},'variant_id':variant_id,'control_unit_id':{'$in':[None,*unit_ids]}}
    rules = await db.file_service_compatibility.find(rule_query,
        {'_id':0,'service_id':1,'control_unit_id':1,'state':1,'confidence':1,'verified_on':1,'source_reference':1},
        session=session).to_list(len(service_ids)*(len(unit_ids)+1))
    lawful = await db.launch_approvals.find_one({'gate':'lawful_catalog','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}}, {'_id':0,'gate':1}, session=session)
    grouped={sid:[] for sid in service_ids}
    for rule in rules:
        grouped[rule['service_id']].append(rule)
    def verified(row):
        return row.get('verification_state')=='confirmed' and row.get('source_reference') and row.get('verified_on')
    rows=[]
    for unit_id in unit_ids or [None]:
        results={}
        ready=lawful and verified(variant) and variant.get('confidence') is not None and (not unit_id or verified(units[unit_id]))
        for sid in service_ids:
            rule=choose_rule(grouped[sid],unit_id)
            state=rule['state'] if rule else 'needs_review'
            if state=='confirmed' and (not ready or not rule.get('source_reference') or not rule.get('verified_on')):
                state='needs_review'
            message={'needs_review':'Compatibility and lawful service availability are not fully confirmed.',
                'unsupported':'This service is not supported for the selected vehicle fitment.',
                'restricted':'This service is restricted for the selected vehicle fitment.'}.get(state)
            results[sid]={'state':state,'verified_on':rule.get('verified_on') if state=='confirmed' else None,
                'confidence':rule.get('confidence') if state=='confirmed' else None,'final_price_available':False,'message':message}
        rows.append(results)
    return rows

# Server-side browser for the staff catalogue. Existing list routes remain for integrations.
BROWSE = {
    'makes': ('vehicle_makes', 'name', ('name','aliases','slug'), None),
    'models': ('vehicle_models', 'name', ('name','aliases','slug'), 'make_id'),
    'variants': ('vehicle_variants','name',('name','generation','engine_code','fuel_type','market'), 'model_id'),
    'control_units': ('vehicle_control_units','manufacturer',('manufacturer','model','hardware_ids','software_ids'),'variant_id'),
    'compatibility_rules': ('file_service_compatibility','service_id',('service_id','state','variant_id'),'variant_id'),
}


@router.get('/browse/{group}', response_model=Result)
async def browse(group: str, q: str='', parent: str='', page: int=1, vehicle_type: VehicleType | None=None,
                 active_only: bool=False, user=Depends(current_user)):
    await _access(user)
    if group not in BROWSE or not 1 <= page <= 100000:
        fail(422,'INVALID_PAGE','Choose a catalogue group and page.')
    table, order, fields, relation = BROWSE[group]
    query = {}
    if parent and relation:
        query[relation] = parent
    if vehicle_type and group in ('makes','models'):
        query['vehicle_types'] = vehicle_type
    if active_only and group!='compatibility_rules':
        query['status'] = 'active'
    if q.strip():
        regex = {'$regex':re.escape(q.strip()[:80]),'$options':'i'}
        query['$or'] = [{field:regex} for field in fields]
    size = 50
    rows, total = await asyncio.gather(
        db[table].find(query,{'_id':0}).sort([(order,1),('id',1)]).skip((page-1)*size).limit(size).to_list(size),
        db[table].count_documents(query))
    related = {}
    parents = rows
    while relation and parents:
        group = {'make_id':'makes','model_id':'models','variant_id':'variants'}[relation]
        ids = list({row[relation] for row in parents if row.get(relation)})
        table, _, _, relation = BROWSE[group]
        parents = await db[table].find({'id':{'$in':ids}},
            {'_id':0,'id':1,'name':1,'model_id':1,'make_id':1,'vehicle_types':1,'generation':1,
             'engine_code':1,'status':1,'record_version':1}).to_list(size)
        related[group] = parents
    return {'items':rows,'total':total,'page':page,'page_size':size,'related':related}
