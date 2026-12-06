"""Stripe Terminal backend. Mobile SDK collection is a separate release gate.

Only the original cashier can retrieve short-lived connection credentials for
an approved pending sale. Never persist or log the client/connection secret.
"""
import re
from core import db,now,fail,audit,transaction
from payment_gateway import gateway
from pos_card_sale import _card_gate,reserve_card,public_sale,settle_card,_release_cancelled

async def stripe_ready():
    await _card_gate(provider_id='stripe')
    gate=await db.launch_approvals.find_one({'gate':'pos_stripe_native_acceptance','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':1})
    if not gate:fail(503,'POS_STRIPE_NATIVE_GATED','Stripe mobile Tap to Pay acceptance is required.')
    adapter=gateway('stripe')
    if adapter.is_live() is not True:fail(503,'POS_CARD_LIVE_REQUIRED','Stripe live mode is required.')
    return adapter

def verify_intent(sale,intent):
    ref=intent.get('id')
    if (not isinstance(ref,str) or not re.fullmatch(r'pi_[A-Za-z0-9_]{1,197}',ref)
            or sale.get('provider_intent_id') not in (None,ref)
            or intent.get('livemode') is not True or intent.get('currency')!='eur'
            or type(intent.get('amount')) is not int or intent['amount']!=sale['amount_total_minor']
            or intent.get('payment_method_types')!=['card_present']
            or (intent.get('metadata') or {}).get('rteq_pos_sale_id')!=sale['id']
            or (intent.get('metadata') or {}).get('rteq_pos_location_id')!=sale['provider_location_id']):
        fail(409,'POS_PROVIDER_MISMATCH','Stripe intent does not match the reserved in-person sale.')

async def start_stripe_sale(cart_id,body,user):
    adapter=await stripe_ready()
    sale=await reserve_card(cart_id,body,user,provider_id='stripe')
    claimed=await db.pos_transactions.update_one({'id':sale['id'],'status':'pending_provider_payment','provider_phase':'ready'},
        {'$set':{'provider_phase':'creating_intent','updated_at':now()}})
    if not claimed.modified_count:return public_sale(await db.pos_transactions.find_one({'id':sale['id']},{'_id':0}))
    try:
        intent=await adapter.create_pos_payment_intent(sale)
        verify_intent(sale,intent)
        if intent.get('status')!='requires_payment_method':raise ValueError('Unexpected intent state')
        await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':'creating_intent'},
            {'$set':{'provider_intent_id':intent['id'],'provider_phase':'awaiting_capture','updated_at':now()}})
    except Exception:
        await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':'creating_intent'},
            {'$set':{'provider_phase':'review_required','error_code':'PROVIDER_ACCEPTANCE_UNCERTAIN','updated_at':now()}})
    return public_sale(await db.pos_transactions.find_one({'id':sale['id']},{'_id':0}))

async def mobile_collection(sale_id,user):
    adapter=await stripe_ready()
    sale=await db.pos_transactions.find_one({'id':sale_id,'cashier_user_id':user['id'],'provider':'stripe',
        'status':'pending_provider_payment','provider_phase':'awaiting_capture'},{'_id':0})
    if not sale or not sale.get('provider_intent_id'):fail(404,'POS_SALE_NOT_FOUND','Pending Stripe sale not found.')
    if not await db.pos_shifts.find_one({'id':sale['shift_id'],'status':'open','cashier_user_id':user['id']},{'_id':1}):
        fail(409,'POS_SHIFT_CHANGED','The original cashier shift must remain open.')
    intent=await adapter.retrieve_pos_payment_intent(sale['provider_intent_id'])
    verify_intent(sale,intent)
    if intent.get('status') not in ('requires_payment_method','requires_confirmation'):
        fail(409,'POS_PAYMENT_REVIEW','Verify the existing payment instead of collecting again.')
    secret=intent.get('client_secret')
    if not isinstance(secret,str) or not secret:fail(409,'POS_PROVIDER_MISMATCH','Missing Stripe collection secret.')
    token=await adapter.pos_connection_token(sale['provider_location_id'])
    return {'sale_id':sale['id'],'location_id':sale['provider_location_id'],'amount_total_minor':sale['amount_total_minor'],
        'currency':'EUR','payment_intent_client_secret':secret,'connection_token':token}

async def verify_stripe_sale(sale,user, *, manager=False):
    adapter=gateway('stripe')
    if adapter.is_live() is not True:fail(503,'POS_CARD_LIVE_REQUIRED','Original provider mode changed.')
    intent=await adapter.retrieve_pos_payment_intent(sale['provider_intent_id'])
    verify_intent(sale,intent)
    if intent.get('status')!='succeeded':return public_sale(sale)
    if intent.get('amount_received')!=sale['amount_total_minor']:fail(409,'POS_PROVIDER_MISMATCH','Captured amount differs.')
    charge=await adapter.retrieve_payment_charge(sale['provider_intent_id'])
    details=charge.get('payment_method_details') or {}
    if (charge.get('id')!=intent.get('latest_charge') or charge.get('payment_intent')!=intent['id']
            or charge.get('livemode') is not True or charge.get('currency')!='eur'
            or charge.get('amount')!=sale['amount_total_minor'] or charge.get('paid') is not True
            or charge.get('captured') is not True or charge.get('status')!='succeeded'
            or charge.get('amount_refunded')!=0 or charge.get('refunds_pending') is not False
            or details.get('type')!='card_present'):
        fail(409,'POS_PROVIDER_MISMATCH','Original Stripe card-present charge requires verification.')
    return await settle_card(sale,user,charge['id'],manager=manager)

async def cancel_stripe_sale(sale,body,user, *, manager=False):
    if not sale.get('provider_intent_id') or sale.get('provider_phase') not in ('awaiting_capture','review_required','cancelling'):
        fail(409,'POS_REFERENCE_REVIEW','Recover the original Stripe intent first.')
    adapter=gateway('stripe')
    if adapter.is_live() is not True:fail(503,'POS_CARD_LIVE_REQUIRED','Original provider mode changed.')
    intent=await adapter.retrieve_pos_payment_intent(sale['provider_intent_id'])
    verify_intent(sale,intent)
    if intent.get('status') not in ('requires_payment_method','requires_confirmation','canceled'):
        fail(409,'POS_PAYMENT_REVIEW','Verify or resolve the existing payment; it may already be authorised.')
    if sale['provider_phase']=='cancelling':
        if intent['status']!='canceled':fail(409,'POS_CANCEL_REVIEW','Cancellation is uncertain; verify the provider first.')
    else:
        claimed=await db.pos_transactions.update_one({'id':sale['id'],'provider':'stripe',
            'status':'pending_provider_payment','provider_phase':sale['provider_phase'],'provider_intent_id':sale['provider_intent_id']},
            {'$set':{'provider_phase':'cancelling','cancel_reason':body.reason,'cancel_requested_by':user['id']}})
        if not claimed.modified_count:fail(409,'POS_PAYMENT_CHANGED','Sale changed.')
        if intent['status']!='canceled':
            try:await adapter.cancel_pos_payment_intent(sale['provider_intent_id'],sale['id'])
            except Exception:
                await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':'cancelling'},
                    {'$set':{'error_code':'CANCEL_ACCEPTANCE_UNCERTAIN'}})
                raise
    verified=await adapter.retrieve_pos_payment_intent(sale['provider_intent_id'])
    verify_intent(sale,verified)
    if verified.get('status')!='canceled' or verified.get('amount_received')!=0:
        fail(409,'POS_CANCEL_UNVERIFIED','Only an unpaid cancelled Stripe intent releases stock.')
    return await _release_cancelled(sale,user,body.reason,'stripe_intent_cancelled',manager=manager)
