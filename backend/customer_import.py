"""Audited, repeat-safe legacy CRM import; source cells are data, never instructions."""
import hashlib
import json
import re
import unicodedata
from collections import Counter
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, ValidationError
from core import Input, document, fail, permissions
from crm import Customer, normalized_customer


class SourceCustomer(Input):
    row: int = Field(ge=2, le=1000000)
    name: str = Field(min_length=1, max_length=250)
    surname: str = Field(default='', max_length=250)
    primary_phone: str = Field(default='', max_length=40)
    secondary_phone: str = Field(default='', max_length=40)
    email: str = Field(default='', max_length=1000)


class CustomerImportFile(Input):
    source_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    filename: str = Field(min_length=6, max_length=120, pattern=r'^[^/\\]+\.xlsx$')
    sheet: str = Field(min_length=1, max_length=80)
    rows: list[SourceCustomer] = Field(min_length=1, max_length=1000)


TAX_LABEL = re.compile(
    r'(?i)(?:Α\s*\.?\s*Φ\s*\.?\s*Μ\.?|A\.?F\.?M\.?|VAT(?:\s*(?:NO\.?|NUMBER))?)'
    r'\s*[:\-]?\s*((?:[A-Z]{2})?\s*(?:[0-9]{9}|[0-9]{8}[A-Z]))\b')


def identity(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(value or '')).casefold() if c.isalnum())


def phone_digits(value):
    return re.sub(r'\D', '', str(value or ''))


def split_tax(value):
    matches = list(TAX_LABEL.finditer(value))
    identifiers = {re.sub(r'\s', '', m[1]).upper() for m in matches}
    if len(identifiers) > 1:
        raise ValueError('A source name contains conflicting tax identifiers.')
    remainder = TAX_LABEL.sub('', value).strip(' ,;:-')
    return remainder, next(iter(identifiers), '')


def prepare_rows(source: CustomerImportFile):
    if len({row.row for row in source.rows}) != len(source.rows):
        raise ValueError('Source row numbers must be unique.')
    prepared = []
    for original in source.rows:
        given, tax1 = split_tax(original.name)
        surname, tax2 = split_tax(original.surname)
        if tax1 and tax2 and tax1 != tax2:
            raise ValueError('A source row contains conflicting tax identifiers.')
        full_name = ' '.join(part for part in (given, surname) if part)
        warnings = []
        phone = '' if original.primary_phone in ('', '0') else original.primary_phone
        secondary = '' if original.secondary_phone in ('', '0') else original.secondary_phone
        if not phone and not secondary:
            warnings.append('missing_phone')
        email = original.email
        if not email:
            warnings.append('missing_email')
        else:
            try:
                # Reuse the CRM validator; do not repair or guess addresses.
                email = Customer(business_name=full_name, name=full_name, email=email).email
            except ValidationError:
                email = ''
                warnings.append('invalid_email_preserved_in_source')
        values = Customer(business_name=full_name, name=full_name, email=email, phone=phone,
            secondary_phone=secondary, country_code='', customer_type='unclassified',
            tax_identification=tax1 or tax2,
            internal_reference=f'{source.filename}:{source.sheet}:{original.row}')
        data = normalized_customer(values.model_dump(exclude={'creation_method', 'vies_lookup_id', 'vies_fallback_acknowledged', 'reason'}))
        row_key = f'rteq-customer-import:{source.source_sha256}:{source.sheet}:{original.row}'
        data['id'] = str(uuid5(NAMESPACE_URL, row_key))
        data['import_provenance'] = {'source_sha256': source.source_sha256, 'filename': source.filename,
            'sheet': source.sheet, 'row': original.row, 'original_cells': original.model_dump(exclude={'row'})}
        prepared.append({'source_row': original.row, 'data': data, 'warnings': warnings})
    emails = Counter(row['data']['email'] for row in prepared if row['data']['email'])
    phones = Counter(row['data'][field] for row in prepared for field in ('phone_normalized', 'secondary_phone_normalized') if row['data'][field])
    for row in prepared:
        data = row['data']
        if data['email'] and emails[data['email']] > 1:
            row['warnings'].append('shared_source_email')
        if any(data[field] and phones[data[field]] > 1 for field in ('phone_normalized', 'secondary_phone_normalized')):
            row['warnings'].append('shared_source_phone')
        data['internal_description'] = 'Legacy import. Country and customer classification were not supplied. ' + ('Review: ' + ', '.join(row['warnings']) if row['warnings'] else '')
        if 'invalid_email_preserved_in_source' in row['warnings']:
            data['internal_description'] += '\nOriginal email entry for review: ' + data['import_provenance']['original_cells']['email']
        data['import_provenance']['warnings'] = row['warnings'].copy()
    return prepared


def build_plan(prepared, existing):
    by_id = {row['id']: row for row in existing}
    planned = []
    for source in prepared:
        data = source['data']
        prior = by_id.get(data['id'])
        if prior:
            provenance = prior.get('import_provenance', {})
            expected = data['import_provenance']
            if any(provenance.get(key) != expected[key] for key in ('source_sha256', 'sheet', 'row')):
                raise ValueError('An existing customer ID conflicts with source provenance.')
            planned.append({**source, 'action': 'already_imported', 'target_id': prior['id']})
            continue
        same_name = [old for old in existing if identity(old.get('business_name')) == identity(data['business_name']) or identity(old.get('name')) == identity(data['name'])]
        strong = []
        for old in same_name:
            old_phones = {phone_digits(old.get(field)) for field in ('phone', 'secondary_phone')} - {''}
            new_phones = {data['phone_normalized'], data['secondary_phone_normalized']} - {''}
            same_email = bool(data['email']) and str(old.get('email') or '').strip().casefold() == data['email'].casefold()
            same_tax = bool(data['tax_identification']) and identity(old.get('tax_identification')) == identity(data['tax_identification'])
            if same_email or same_tax or old_phones & new_phones:
                strong.append(old)
        conflicting_tax = any(data['tax_identification'] and old.get('tax_identification') and identity(data['tax_identification']) != identity(old['tax_identification']) for old in strong)
        if len(strong) > 1 or conflicting_tax:
            planned.append({**source, 'action': 'review_required', 'target_id': None})
        elif strong:
            planned.append({**source, 'action': 'matched_existing', 'target_id': strong[0]['id']})
        else:
            planned.append({**source, 'action': 'create', 'target_id': data['id']})
    return planned


def plan_digest(plan):
    # Pin the complete source mapping and decisions, including IDs; never log it.
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def summary(plan):
    counts = Counter(row['action'] for row in plan)
    warnings = Counter(warning for row in plan for warning in row['warnings'])
    return {'source_rows': len(plan), 'actions': dict(counts), 'warnings': dict(warnings), 'plan_sha256': plan_digest(plan)}


async def load_plan(database, prepared, session=None):
    fields = {'_id': 0, 'id': 1, 'business_name': 1, 'name': 1, 'email': 1, 'phone': 1,
        'secondary_phone': 1, 'tax_identification': 1, 'import_provenance': 1}
    existing = await database.customers.find({}, fields, session=session).limit(50001).to_list(50001)
    if len(existing) > 50000:
        fail(409, 'IMPORT_REVIEW_REQUIRED', 'This import needs a bounded matching query for the current database size.')
    return build_plan(prepared, existing)


def authorize_import(actor):
    if not actor or actor.get('status') != 'active' or 'super_admin' not in actor.get('roles', []) or 'customer.write' not in permissions(actor):
        fail(403, 'IMPORT_FORBIDDEN', 'An active Super Admin with customer write permission is required.')


async def commit_import(database, client, prepared, actor, expected_plan):
    authorize_import(actor)
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Customer import requires a transaction-capable database.')
    async def commit(session):
        # Revalidate source decisions in the same snapshot as the inserts.
        plan = await load_plan(database, prepared, session)
        if plan_digest(plan) != expected_plan:
            fail(409, 'IMPORT_PLAN_CHANGED', 'Customer matches changed. Review a fresh preview before importing.')
        if any(row['action'] == 'review_required' for row in plan):
            fail(409, 'IMPORT_REVIEW_REQUIRED', 'Resolve ambiguous existing-customer matches before importing.')
        for item in plan:
            if item['action'] != 'create':
                continue
            data = item['data']
            row = document(**data, owner_org_id='rteq', source='legacy_import', created_by=actor['id'],
                marketing_consent=False, onboarding_state='ready', portal_enabled=False, mobile_enabled=False,
                notification_email=False, vat_validation={'state': 'unverified', 'source': 'legacy_import'})
            await database.customers.insert_one(row, session=session)
            await database.wallets.insert_one(document(customer_id=data['id'], available=0, reserved=0), session=session)
            # Use the provided database, including the transaction-bound audit.
            await database.audit_events.insert_one(document(actor_user_id=actor['id'], actor_name=actor.get('name', 'Super Admin'),
                action='customer.imported', entity_type='customer', entity_id=data['id'], before=None,
                after={'source_sha256': data['import_provenance']['source_sha256'], 'sheet': data['import_provenance']['sheet'],
                    'row': item['source_row'], 'warnings': item['warnings']}), session=session)
        result = summary(plan)
        result['mappings'] = [{'source_row': item['source_row'], 'customer_id': item['target_id'], 'action': item['action']} for item in plan]
        return result
    async with await client.start_session() as session:
        return await session.with_transaction(commit)
