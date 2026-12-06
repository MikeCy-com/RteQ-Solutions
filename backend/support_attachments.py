"""Private, scanned attachments for customer support tickets."""
import asyncio
import hashlib
import os
import secrets
from pathlib import Path
from urllib.parse import quote

import requests
from fastapi import APIRouter, Depends, File, Response, UploadFile

from auth import current_user
from core import audit, db, document, fail, rate_limit, require, staff
from crm import entitlement
from storage import get_tuning_file_object, put_object, validated_content_type, image_file_signature_matches
from private_file_storage import save_private_file, PrivateFileStorageUnavailable
from support import get_ticket

router = APIRouter()
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.txt', '.log', '.csv'}
_MAGIC = {'.pdf': b'%PDF-', '.png': b'\x89PNG\r\n\x1a\n', '.jpg': b'\xff\xd8', '.jpeg': b'\xff\xd8'}


def safe_attachment_filename(filename):
    return Path((filename or 'attachment').replace('\\', '/')).name[:180]


def attachment_view(row):
    return {key: row[key] for key in (
        'id', 'ticket_id', 'original_filename', 'content_type', 'size', 'status', 'created_at'
    ) if key in row}


def scan_collection_for_kind(asset_kind):
    collections = {'file_asset': 'file_assets', 'ticket_attachment': 'ticket_attachments',
                   'customer_document': 'customer_documents'}
    if asset_kind not in collections:
        raise ValueError('Unsupported file scan asset kind.')
    return collections[asset_kind]


async def ensure_indexes():
    from id_index_migration import ensure_unique_sparse_id_index
    await ensure_unique_sparse_id_index(db.ticket_attachments)
    await db.ticket_attachments.create_index(
        [('ticket_id', 1), ('created_at', 1), ('id', 1)], name='support_attachment_ticket_timeline'
    )
    await db.ticket_attachments.create_index(
        [('status', 1), ('created_at', 1)], name='support_attachment_scan_recovery'
    )


async def _authorized_ticket(user, ticket_id, write=False):
    ticket = await get_ticket(user, ticket_id)
    if ticket.get('_skill_claimable'):
        fail(404, 'NOT_FOUND', 'Request not found.')
    permission = 'support.write' if write else 'support.read'
    from core import customer_record
    customer = await customer_record(user, ticket['customer_id'], permission)
    if staff(user):
        await require(user, permission)
    if write:
        if ticket.get('status') == 'closed':
            fail(409, 'TICKET_CLOSED', 'Attachments cannot be added to a closed request.')
        if not staff(user) and ticket.get('category') == 'technical' and not await entitlement(ticket['customer_id'], ticket.get('tool_id')):
            fail(409, 'ENTITLEMENT_REQUIRED', 'Active support entitlement required. Contact RTEQ for activation or renewal.')
    return ticket, customer


@router.post('/support/tickets/{ticket_id}/attachments', response_model=dict)
async def upload_ticket_attachment(ticket_id: str, file: UploadFile = File(...), user=Depends(current_user)):
    await rate_limit('support-attachment:' + user['id'], 20, 300)
    ticket, _ = await _authorized_ticket(user, ticket_id, write=True)
    filename = safe_attachment_filename(file.filename)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        fail(422, 'FILE_TYPE_REJECTED', 'Choose a PDF, image, CSV, TXT or LOG file.')
    data = await file.read(MAX_ATTACHMENT_BYTES + 1)
    if not data or len(data) > MAX_ATTACHMENT_BYTES:
        fail(422, 'FILE_SIZE_REJECTED', 'Files must be between 1 byte and 20 MB.')
    if data.startswith((b'MZ', b'\x7fELF')):
        fail(422, 'FILE_TYPE_REJECTED', 'Executable files are not permitted.')
    if not image_file_signature_matches(ext,data) or (ext in _MAGIC and not data.startswith(_MAGIC[ext])):
        fail(422, 'FILE_TYPE_REJECTED', 'File contents do not match the extension.')
    content_type = validated_content_type(ext, data)
    try:
        if (os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or '').strip():
            storage_path = await asyncio.to_thread(save_private_file, data, ext)
        else:
            app_name = (os.environ.get('STORAGE_APP_NAME') or '').strip()
            if not app_name:
                fail(503, 'STORAGE_NOT_CONFIGURED', 'Private file storage is not configured.')
            object_path = f"{app_name}/private/{ticket['customer_id']}/support/{secrets.token_hex(24)}{ext}"
            stored = await asyncio.to_thread(put_object, object_path, data, 'application/octet-stream')
            storage_path = stored['path']
    except (requests.RequestException, PrivateFileStorageUnavailable, KeyError):
        fail(503, 'STORAGE_UNAVAILABLE', 'Private storage is temporarily unavailable.')
    row = document(
        customer_id=ticket['customer_id'], ticket_id=ticket_id, original_filename=filename,
        content_type=content_type, storage_path=storage_path, sha256=hashlib.sha256(data).hexdigest(),
        size=len(data), status='quarantined', created_by=user['id'], is_deleted=False,
        retention_policy='retain_until_manual_review', retention_review_status='pending',
    )
    await db.ticket_attachments.insert_one(row.copy())
    from file_scan_worker import enqueue_asset_scan
    await enqueue_asset_scan(row['id'], asset_kind='ticket_attachment')
    await audit(user, 'support.attachment_uploaded', 'ticket_attachment', row['id'],
                after={'ticket_id': ticket_id, 'status': 'quarantined', 'size': len(data)})
    return attachment_view(row)


@router.get('/support/attachments/{attachment_id}/download')
async def download_ticket_attachment(attachment_id: str, user=Depends(current_user)):
    row = await db.ticket_attachments.find_one(
        {'id': attachment_id, 'is_deleted': {'$ne': True}}, {'_id': 0}
    )
    if not row:
        fail(404, 'NOT_FOUND', 'Attachment not found.')
    ticket, _ = await _authorized_ticket(user, row['ticket_id'], write=False)
    if row.get('customer_id') != ticket['customer_id']:
        fail(404, 'NOT_FOUND', 'Attachment not found.')
    if row.get('status') != 'clean':
        fail(403, 'FILE_QUARANTINED', 'This attachment is not cleared for download.')
    try:
        data = await asyncio.to_thread(get_tuning_file_object, row['storage_path'])
    except (requests.RequestException, PrivateFileStorageUnavailable, KeyError):
        fail(503, 'STORAGE_UNAVAILABLE', 'File download is temporarily unavailable.')
    if len(data) != row.get('size') or hashlib.sha256(data).hexdigest() != row.get('sha256'):
        fail(503, 'INTEGRITY_FAILED', 'File integrity verification failed.')
    await audit(user, 'support.attachment_downloaded', 'ticket_attachment', attachment_id)
    return Response(data, media_type=row.get('content_type') or 'application/octet-stream', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(row['original_filename']),
        'Cache-Control': 'no-store',
    })
