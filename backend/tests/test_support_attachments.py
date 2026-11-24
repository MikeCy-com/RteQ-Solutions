"""Unit coverage for support attachment boundaries and scan routing."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_support_attachment_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest

from support_attachments import (
    ALLOWED_EXTENSIONS, attachment_view, safe_attachment_filename, scan_collection_for_kind,
)


def test_support_attachment_upload_types_are_documents_images_and_logs_only():
    assert ALLOWED_EXTENSIONS == {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.txt', '.log', '.csv'}
    assert '.bin' not in ALLOWED_EXTENSIONS
    assert '.exe' not in ALLOWED_EXTENSIONS


def test_support_attachment_filename_discards_client_path_components_and_bounds_length():
    assert safe_attachment_filename(r'C:\\private\\diagnostics\\report.log') == 'report.log'
    assert len(safe_attachment_filename('a' * 300 + '.txt')) == 180


def test_support_attachment_views_do_not_expose_private_storage_or_retention_fields():
    view = attachment_view({
        'id': 'attachment-1', 'ticket_id': 'ticket-1', 'original_filename': 'report.pdf',
        'content_type': 'application/pdf', 'size': 64, 'status': 'quarantined',
        'created_at': '2026-10-23T10:00:00+00:00', 'storage_path': 'private/path',
        'sha256': 'secret-hash', 'customer_id': 'customer-1',
        'retention_policy': 'retain_until_manual_review', 'retention_review_status': 'pending',
    })
    assert view == {
        'id': 'attachment-1', 'ticket_id': 'ticket-1', 'original_filename': 'report.pdf',
        'content_type': 'application/pdf', 'size': 64, 'status': 'quarantined',
        'created_at': '2026-10-23T10:00:00+00:00',
    }


def test_scan_queue_routes_only_supported_asset_kinds():
    assert scan_collection_for_kind('file_asset') == 'file_assets'
    assert scan_collection_for_kind('ticket_attachment') == 'ticket_attachments'
    assert scan_collection_for_kind('customer_document') == 'customer_documents'
    with pytest.raises(ValueError):
        scan_collection_for_kind('invalid_asset')
