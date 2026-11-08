"""Account-owned Shop favourites backed by canonical published product records."""
from fastapi import APIRouter, Depends
from core import db, Result, fail
from auth import current_user

router = APIRouter(prefix='/shop')

def _customer_account(user):
    if not set(user.get('roles', [])) & {'customer', 'dealer'}:
        fail(403, 'CUSTOMER_ACCOUNT_REQUIRED', 'Sign in with a customer account to save favourites.')

async def _visible_ids(user):
    saved = [id for id in user.get('favorite_product_ids', []) if isinstance(id, str)][:50]
    if not saved:
        return []
    rows = await db.products.find(
        {'id':{'$in':saved}, 'status':'published', 'channels':'website'},
        {'_id':0, 'id':1}).to_list(50)
    visible = {row['id'] for row in rows}
    return [id for id in saved if id in visible]

@router.get('/favorites', response_model=Result)
async def favorites(user=Depends(current_user)):
    _customer_account(user)
    return {'ids':await _visible_ids(user)}

@router.put('/favorites/{product_id}', response_model=Result)
async def favorite_add(product_id: str, user=Depends(current_user)):
    _customer_account(user)
    if len(product_id)>100:
        fail(422,'INVALID_PRODUCT','Invalid product ID.')
    product = await db.products.find_one(
        {'id':product_id, 'status':'published', 'channels':'website'}, {'_id':0,'id':1})
    if not product:
        fail(404,'PRODUCT_UNAVAILABLE','Product is not available in the Shop.')
    saved = user.get('favorite_product_ids', [])
    if product_id not in saved and len(saved)>=50:
        fail(409,'FAVORITES_LIMIT','You can save up to 50 products.')
    await db.users.update_one({'id':user['id']},{'$addToSet':{'favorite_product_ids':product_id}})
    return {'ids':await _visible_ids({**user,'favorite_product_ids':list(dict.fromkeys([*saved,product_id]))})}

@router.delete('/favorites/{product_id}', response_model=Result)
async def favorite_remove(product_id: str, user=Depends(current_user)):
    _customer_account(user)
    await db.users.update_one({'id':user['id']},{'$pull':{'favorite_product_ids':product_id}})
    return {'ids':[id for id in await _visible_ids(user) if id!=product_id]}
