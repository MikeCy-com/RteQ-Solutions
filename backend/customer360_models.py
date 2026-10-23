"""Validated customer-domain inputs; financial requests never masquerade as postings."""
from datetime import datetime, timezone
from typing import Literal
from pydantic import Field, EmailStr, model_validator, field_validator
from core import Input

class Versioned(Input):
    record_version:int|None=Field(default=None,ge=1)

class Endpoint(Input):
    id:str|None=Field(default=None,max_length=100)
    name:str=Field(min_length=2,max_length=120)
    platform:Literal['windows','android']
    teamviewer_id:str=Field(min_length=6,max_length=20,pattern=r'^[0-9 ]+$')
    device_identifier:str=Field(default='',max_length=160)
    preparation:str=Field(default='',max_length=2000)
    enabled:bool=True

class Tool(Versioned):
    name:str=Field(min_length=2,max_length=180)
    brand:str=Field(min_length=1,max_length=120)
    product_id:str|None=Field(default=None,max_length=100)
    sku:str=Field(default='',max_length=120)
    serial_number:str=Field(min_length=2,max_length=160)
    internal_tool_id:str=Field(default='',max_length=100)
    purchase_date:str=Field(default='',max_length=40)
    purchase_reference:str=Field(default='',max_length=160)
    selling_company:str=Field(default='',max_length=180)
    warranty_start:str=Field(default='',max_length=40)
    warranty_end:str=Field(default='',max_length=40)
    status:Literal['active','inactive','repair','retired','transferred']='active'
    technician_group:str=Field(default='',max_length=120)
    internal_notes:str=Field(default='',max_length=5000)
    remote_endpoints:list[Endpoint]=Field(default_factory=list,max_length=20)
    @model_validator(mode='after')
    def dates(self):
        for name in ('purchase_date','warranty_start','warranty_end'):
            if getattr(self,name):datetime.fromisoformat(getattr(self,name))
        if self.warranty_start and self.warranty_end and self.warranty_end<self.warranty_start:
            raise ValueError('Warranty expiration must follow its start.')
        ids=[e.teamviewer_id.replace(' ','') for e in self.remote_endpoints]
        if len(ids)!=len(set(ids)):raise ValueError('TeamViewer IDs must be unique within the tool.')
        return self

class License(Versioned):
    name:str=Field(min_length=2,max_length=180)
    tool_id:str|None=None
    license_type:str=Field(default='standard',min_length=1,max_length=100)
    activation_reference:str=Field(default='',max_length=200)
    starts_at:str
    ends_at:str
    renewal_date:str=Field(default='',max_length=40)
    status:Literal['active','expired','suspended','cancelled']='active'
    renewal_price_minor:int=Field(default=0,ge=0,le=100000000)
    currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    purchase_reference:str=Field(default='',max_length=160)
    internal_notes:str=Field(default='',max_length=5000)
    categories:list[Literal['technical','remote','diagnostics','programming','file_services']]=Field(default_factory=lambda:['technical'],max_length=5)
    remote_eligible:bool=False
    conditions:str=Field(default='',max_length=2000)
    provider:str=Field(default='',max_length=180)
    billing_frequency:Literal['monthly','quarterly','annual','other']='annual'
    cancellation_details:str=Field(default='',max_length=2000)
    alert_days:list[int]=Field(default_factory=lambda:[30,14,7],max_length=10)
    @model_validator(mode='after')
    def dates(self):
        for k in ('starts_at','ends_at'):
            d=datetime.fromisoformat(getattr(self,k).replace('Z','+00:00'))
            setattr(self,k,d.replace(tzinfo=timezone.utc).isoformat() if not d.tzinfo else d.astimezone(timezone.utc).isoformat())
        if self.ends_at<=self.starts_at:raise ValueError('Expiration must follow the start date.')
        if self.renewal_date:datetime.fromisoformat(self.renewal_date)
        if any(x<0 or x>365 for x in self.alert_days):raise ValueError('Alert days must be between 0 and 365.')
        self.alert_days=sorted(set(self.alert_days),reverse=True)
        return self

class LicenseAction(Versioned):
    action:Literal['renew','suspend','reactivate','cancel']
    reason:str=Field(min_length=3,max_length=2000)
    ends_at:str|None=None
    purchase_reference:str=Field(default='',max_length=160)

class Contact(Versioned):
    name:str=Field(min_length=2,max_length=160)
    first_name:str=Field(default='',max_length=80)
    last_name:str=Field(default='',max_length=80)
    email:EmailStr
    phone:str=Field(default='',max_length=40)
    mobile:str=Field(default='',max_length=40)
    position:str=Field(default='',max_length=120)
    language:Literal['en','el']='en'
    primary:bool=False
    billing:bool=False
    technical:bool=False
    transactional_email:bool=True
    portal_user_id:str|None=None
    portal_enabled:bool=False
    portal_permissions:list[Literal['customer.read','tools.read','tools.write','licenses.read','support.read','support.write','file.read','file.write','finance.read','finance.write','message.read','message.write','remote.read','remote.write','customer.documents.read']]=Field(default_factory=lambda:['customer.read','tools.read','licenses.read','support.read','support.write','message.read','message.write'],max_length=16)

class CustomerVehicleControlUnit(Input):
    unit_type:Literal['ecu','tcu','other']='ecu'
    manufacturer:str=Field(default='',max_length=120)
    model:str=Field(default='',max_length=120)
    hardware_ids:list[str]=Field(default_factory=list,max_length=20)
    software_ids:list[str]=Field(default_factory=list,max_length=20)
    calibration_ids:list[str]=Field(default_factory=list,max_length=20)

    @field_validator('hardware_ids','software_ids','calibration_ids',mode='before')
    @classmethod
    def clean_identifiers(cls,value):
        if value is None:return []
        if not isinstance(value,list):raise ValueError('Identifiers must be provided as a list.')
        cleaned=[];seen=set()
        for identifier in value:
            if not isinstance(identifier,str):raise ValueError('Identifiers must be text.')
            identifier=identifier.strip()
            if not identifier:continue
            if len(identifier)>160:raise ValueError('Identifiers must be 160 characters or less.')
            key=identifier.casefold()
            if key not in seen:cleaned.append(identifier);seen.add(key)
        return cleaned


class Vehicle(Versioned):
    make:str=Field(min_length=1,max_length=80)
    model:str=Field(min_length=1,max_length=100)
    year:int|None=Field(default=None,ge=1900,le=datetime.now(timezone.utc).year+2)
    engine:str=Field(default='',max_length=120)
    transmission:str=Field(default='',max_length=120)
    fuel_type:str=Field(default='',max_length=80)
    ecu_identifier:str=Field(default='',max_length=160)
    tcu_identifier:str=Field(default='',max_length=160)
    technical_control_units:list[CustomerVehicleControlUnit]=Field(default_factory=list,max_length=20)
    # Masked values are accepted so an unchanged identifier can round-trip from
    # an ordinary Customer 360 edit without requiring reveal access.
    vin:str=Field(default='',max_length=17,pattern=r'^(?:[A-HJ-NPR-Z0-9]{0,17}|•{1,16}.{1,4})$')
    license_plate:str=Field(default='',max_length=30)
    registration_country:str=Field(default='',max_length=2,pattern=r'^[A-Z]{0,2}$')
    mileage_km:int|None=Field(default=None,ge=0,le=2000000)
    modifications:str=Field(default='',max_length=2000)
    technical_details:str=Field(default='',max_length=2000)
    internal_notes:str=Field(default='',max_length=5000)

class Note(Versioned):
    text:str=Field(min_length=1,max_length=10000)
    category:str=Field(default='',max_length=80)
    priority:Literal['normal','high','urgent']='normal'
    pinned:bool=False
    attachment_id:str|None=Field(default=None,max_length=100)
    reminder_at:str|None=Field(default=None,max_length=40)
    mention_user_id:str|None=Field(default=None,max_length=100)
    @model_validator(mode='after')
    def reminder_is_utc(self):
        if self.reminder_at:
            try:
                value=datetime.fromisoformat(self.reminder_at.replace('Z','+00:00'))
            except ValueError as exc:
                raise ValueError('Enter a valid reminder date and time.') from exc
            if value.tzinfo is None:
                raise ValueError('Reminder date and time must include a timezone.')
            self.reminder_at=value.astimezone(timezone.utc).isoformat()
        return self

class Settings(Versioned):
    status:Literal['active','inactive','suspended','blocked']='active'
    portal_enabled:bool=True
    mobile_enabled:bool=True
    support_enabled:bool=True
    file_services_enabled:bool=True
    wallet_enabled:bool=True
    account_manager_id:str|None=None
    default_technician_group:str=Field(default='',max_length=120)
    relationship_source:Literal['direct','dealer']='direct'
    owner_org_id:str=Field(default='rteq',min_length=1,max_length=100)
    notification_in_app:bool=True
    notification_email:bool=True
    reason:str=Field(min_length=3,max_length=2000)

class ConsentRecord(Input):
    sender_org_id:str=Field(min_length=1,max_length=100)
    channel:Literal['email','sms','phone','portal']='email'
    purpose:Literal['marketing']='marketing'
    allowed:bool
    source:str=Field(min_length=3,max_length=300)
    evidence_reference:str=Field(min_length=3,max_length=500)

class InvoiceLine(Input):
    description:str=Field(min_length=2,max_length=500)
    quantity:int=Field(gt=0,le=10000)
    unit_price_minor:int=Field(ge=0,le=100000000)
    discount_minor:int=Field(default=0,ge=0)
    tax_treatment:str=Field(default='pending_review',max_length=120)

class InvoiceDraft(Input):
    lines:list[InvoiceLine]=Field(min_length=1,max_length=100)
    currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    due_date:str=Field(default='',max_length=40)
    notes:str=Field(default='',max_length=2000)

class WalletRequest(Input):
    amount_tokens:int=Field(gt=0,le=100000)
    payment_source:Literal['customer_payment','dealer','internal_adjustment','promotional_credit','refund_reversal']
    method:Literal['bank','cash','card','online','other','not_applicable']
    reference:str=Field(min_length=3,max_length=160)
    transaction_date:str
    reason:str=Field(min_length=3,max_length=2000)
    notes:str=Field(default='',max_length=2000)
    invoice_decision:Literal['create','link','existing_payment','skip']
    invoice_id:str|None=None
    payment_id:str|None=None

class PaymentRequest(Input):
    amount_minor:int=Field(gt=0,le=100000000)
    currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    payment_date:str
    method:Literal['bank','cash','card','online','other']
    reference:str=Field(min_length=3,max_length=160)
    invoice_id:str|None=None
    notes:str=Field(default='',max_length=2000)
