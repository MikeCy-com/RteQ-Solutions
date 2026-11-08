"""Customer-visible communication history; source records retain their own access rules."""
import asyncio
import base64
import binascii
import json
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from auth import current_user
from core import Result, customer_scope, db, fail
from customer360_policy import allowed, authorize

router = APIRouter()


def decode_cursor(value):
    if value is None:
        return None
    try:
        raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
        position = json.loads(raw)
        if (not isinstance(position, list) or len(position) != 2
                or not all(isinstance(part, str) for part in position)
                or not position[1].startswith(('portal:', 'support:', 'email:'))
                or datetime.fromisoformat(position[0]).utcoffset() is None):
            raise ValueError('Invalid position')
        return position
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        fail(422, 'INVALID_COMMUNICATION_CURSOR', 'Reload the communication history to continue.')


def encode_cursor(row):
    value = json.dumps([row['occurred_at'], row['id']], separators=(',', ':')).encode()
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


def source_pipeline(cid, kind, parent_query, position, limit):
    email = kind == 'email'
    ticket = kind != 'portal'
    query = {'matched_customer_id' if email else 'customer_id': cid}
    if email:
        query.update(status={'$in': ['ticket_created', 'linked']}, reviewed_at={'$type': 'string'})
    else:
        query['internal'] = False
        if ticket:
            # Imported emails are represented by their reviewed source, once, at received_at.
            query['author_id'] = {'$not': {'$regex': '^inbound-email:'}}
    return [
        {'$match': query},
        {'$lookup': {
            'from': 'tickets' if ticket else 'conversations',
            'let': {'parent_id': '$ticket_id' if ticket else '$conversation_id'},
            'pipeline': [{'$match': {**parent_query, 'customer_id': cid,
                '$expr': {'$eq': ['$id', '$$parent_id']}}},
                {'$project': {'_id': 0, 'id': 1, 'subject': 1}}],
            'as': 'thread',
        }},
        {'$unwind': '$thread'},
        {'$project': {
            '_id': 0,
            'id': {'$concat': [kind + ':', '$id']},
            'channel': {'$literal': 'email' if email else ('support' if ticket else 'portal')},
            'thread_type': {'$literal': 'ticket' if ticket else 'conversation'},
            'thread_id': '$thread.id',
            'subject': '$subject' if email else '$thread.subject',
            'body': '$text_body' if email else '$body',
            'author_name': {'$cond': [{'$ne': [{'$ifNull': ['$sender_name', '']}, '']},
                '$sender_name', '$sender_email']} if email else '$author_name',
            'occurred_at': {'$ifNull': ['$received_at', '$created_at']} if email else '$created_at',
        }},
        *([{'$match': {'$or': [
            {'occurred_at': {'$lt': position[0]}},
            {'occurred_at': position[0], 'id': {'$lt': position[1]}},
        ]}}] if position else []),
        {'$sort': {'occurred_at': -1, 'id': -1}},
        {'$limit': limit + 1},
    ]


@router.get('/communications', response_model=Result)
async def communications(cid: str, cursor: str | None = Query(None, max_length=2048),
        limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await authorize(user, cid, 'message.read')
    position = decode_cursor(cursor)
    sources = [('communications', 'portal', {})]
    if await allowed(user, cid, 'support.read'):
        # A message permission alone must never grant access to a support record.
        scope = await customer_scope(user, 'support.read')
        if await db.customers.find_one({'$and': [scope, {'id': cid}]}, {'_id': 0, 'id': 1}):
            ticket_query = {}
            roles = set(user.get('roles', [])) | set(user.get('_role_scope_profiles', []))
            if 'technician' in roles and not roles & {'admin', 'super_admin', 'tuning_manager', 'customer_support'}:
                ticket_query['assigned_user_id'] = user['id']
            sources.extend([('ticket_messages', 'support', ticket_query),
                ('inbound_support_emails', 'email', ticket_query)])
    pages = await asyncio.gather(*[
        db[collection].aggregate(source_pipeline(cid, kind, parent_query, position, limit)).to_list(limit + 1)
        for collection, kind, parent_query in sources
    ])
    # Each source is bounded to one page plus a lookahead before the global merge.
    rows = sorted((row for page in pages for row in page),
        key=lambda row: (row['occurred_at'], row['id']), reverse=True)
    return {'items': rows[:limit], 'next_cursor': encode_cursor(rows[limit - 1]) if len(rows) > limit else None}

@router.get('/website-chats', response_model=Result)
async def customer_website_chats(cid:str,user=Depends(current_user)):
    """Only authenticated account-owned conversations explicitly linked to this customer."""
    await authorize(user,cid,'message.read')
    items=await db.website_chats.find({'customer_id':cid,'user_id':{'$type':'string'}},
        {'_id':0,'id':1,'subject':1,'status':1,'created_at':1,'updated_at':1,'last_message_at':1,'user_id':1}
    ).sort('created_at',-1).limit(50).to_list(50)
    return {'conversations':items}

@router.get('/website-chats/{chat_id}', response_model=Result)
async def customer_website_chat_detail(cid:str,chat_id:str,user=Depends(current_user)):
    await authorize(user,cid,'message.read')
    record=await db.website_chats.find_one({'id':chat_id,'customer_id':cid,'user_id':{'$type':'string'}},
        {'_id':0,'id':1,'subject':1,'status':1,'created_at':1,'customer_id':1})
    if not record:fail(404,'CHAT_NOT_FOUND','Account conversation not found.')
    from website_chat import safe_message
    messages=await db.website_chat_messages.find({'chat_id':chat_id},
        {'_id':0,'source_ids':0,'image_sha256':0,'storage_path':0}).sort('created_at',1).limit(180).to_list(180)
    return {'chat':record,'messages':[safe_message(message) for message in messages]}
