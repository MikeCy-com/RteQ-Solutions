"""Customer domain authorization and safe response projections, shared by old/new APIs."""
from core import db,permissions,staff,customer_record,require,fail
from sensitive_data import decrypt_identifier,mask_identifier

DOMAINS={
 'business':'customer.read','contacts':'customer.read','tools':'tools.read',
 'loyalty':'tuning.points.read',
 'licenses':'licenses.read','files':'file.read','accounting':'finance.read',
 'support':'support.read','remote':'remote.read','communications':'message.read',
 'vehicles':'tools.read','documents':'customer.documents.read',
 'consent':'customer.consent.read','notes':'customer.notes.read',
 'activity':'customer.activity.read','settings':'customer.settings.write'}

async def authorize(user,cid,permission):
    if permission in ('licenses.write','finance.write') and not staff(user):
        fail(403,'STAFF_ONLY','This administrative action is restricted to authorized staff.')
    if permission.startswith(('customer.notes.','customer.settings.','customer.activity.','customer.consent.')) and not staff(user):
        fail(403,'STAFF_ONLY','This customer section is restricted to authorized staff.')
    if staff(user):await require(user,permission)
    return await customer_record(user,cid,permission)

async def allowed(user,cid,permission):
    if staff(user):return permission in permissions(user)
    if permission.startswith(('customer.notes.','customer.settings.','customer.activity.','customer.consent.')):return False
    from core import customer_scope
    scope=await customer_scope(user,permission)
    return bool(await db.customers.find_one({'$and':[scope,{'id':cid}]},{'_id':0,'id':1}))

def customer_view(row,user):
    grants=permissions(user) if staff(user) else set()
    if 'customer.write' in grants:
        return {k:v for k,v in row.items() if k not in (
            'phone_normalized','secondary_phone_normalized',
            'creation_request_key','creation_request_hash','business_application')}
    fields=('id','business_name','legal_name','name','email','phone',
        'secondary_phone','country_code','city','address','postal_code',
        'vat_number','vat_validation','customer_type','status','owner_org_id',
        'source','created_at','updated_at','record_version',
        'billing_address','shipping_address')
    if 'customer.settings.write' in grants:
        # A scoped settings writer needs actual saved values, not the UI's
        # permissive defaults. This is not permission to read private notes,
        # remote-access secrets, financial ledgers or other customer fields.
        fields+=('onboarding_state','business_approval_state','portal_enabled','mobile_enabled','support_enabled',
            'file_services_enabled','wallet_enabled','notification_in_app',
            'notification_email','account_manager_id',
            'default_technician_group','relationship_source')
    return {k:row[k] for k in fields if k in row}

def technical_view(row,user):
    r={k:v for k,v in row.items() if k not in ('_id','dedupe_key','active_key')}
    for field in ('vin','license_plate'):
        encrypted=f'{field}_encrypted'
        if field in r or encrypted in r:
            value=decrypt_identifier(r,field)
            r[field]=mask_identifier(value)
            r[f'{field}_available']=bool(value)
            r.pop(encrypted,None)
    if not staff(user):
        for key in ('internal_notes','history','created_by','activation_reference','reminder_at','mention_user_id'):r.pop(key,None)
    if staff(user) and 'finance.read' not in permissions(user) and 'licenses.write' not in permissions(user):
        r.pop('renewal_price_minor',None)
    if staff(user) and 'remote.read' not in permissions(user):r.pop('remote_endpoints',None)
    if not (staff(user) and 'customer.settings.write' in permissions(user)):
        for key in ('portal_user_id','portal_permissions','portal_enabled','portal_access'):
            r.pop(key,None)
    return r
