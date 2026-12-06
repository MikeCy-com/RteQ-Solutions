"""Vehicle-linked customer document validation."""
import os
import asyncio
from io import BytesIO
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_customer360_vehicle_documents_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException, UploadFile

import customer360_documents
from customer360_documents import validate_document_link


@pytest.mark.parametrize(
    ('category', 'extension'),
    [('vehicle_photo', '.png'), ('vehicle_photo', '.jpg'), ('diagnostic_report', '.pdf'), ('diagnostic_report', '.csv')],
)
def test_vehicle_documents_require_a_vehicle_and_customer_visibility(category, extension):
    assert validate_document_link(category, 'customer', 'vehicle-1', extension) is None


def test_vehicle_documents_require_a_vehicle():
    with pytest.raises(HTTPException) as exc:
        validate_document_link('diagnostic_report', 'customer', None, '.pdf')

    assert exc.value.status_code == 422
    assert exc.value.detail['code'] == 'VEHICLE_REQUIRED'


def test_vehicle_documents_are_customer_visible():
    with pytest.raises(HTTPException) as exc:
        validate_document_link('vehicle_photo', 'staff', 'vehicle-1', '.jpg')

    assert exc.value.status_code == 422
    assert exc.value.detail['code'] == 'CUSTOMER_VISIBILITY_REQUIRED'


def test_vehicle_photos_reject_non_image_extensions():
    with pytest.raises(HTTPException) as exc:
        validate_document_link('vehicle_photo', 'customer', 'vehicle-1', '.pdf')

    assert exc.value.status_code == 422
    assert exc.value.detail['code'] == 'FILE_TYPE_REJECTED'


def test_only_vehicle_document_categories_can_link_a_vehicle():
    with pytest.raises(HTTPException) as exc:
        validate_document_link('support', 'customer', 'vehicle-1', '.pdf')

    assert exc.value.status_code == 422
    assert exc.value.detail['code'] == 'VEHICLE_CATEGORY_REQUIRED'


def test_vehicle_document_cannot_link_to_another_customers_vehicle(monkeypatch):
    queries = []

    class Vehicles:
        async def find_one(self, query, projection):
            queries.append(query)
            return None

    async def authorize(user, customer_id, permission):
        return None

    async def rate_limit(*args):
        return None

    monkeypatch.setattr(customer360_documents, 'authorize', authorize)
    monkeypatch.setattr(customer360_documents, 'staff', lambda user: True)
    monkeypatch.setattr(customer360_documents, 'rate_limit', rate_limit)
    monkeypatch.setattr(customer360_documents, 'db', SimpleNamespace(vehicles=Vehicles()))

    with pytest.raises(HTTPException) as exc:
        asyncio.run(customer360_documents.upload_document(
            'customer-a',
            UploadFile(filename='vehicle.jpg', file=BytesIO(b'not read before ownership check')),
            'vehicle_photo',
            'customer',
            'vehicle-b',
            {'id': 'staff-1'},
        ))

    assert exc.value.status_code == 404
    assert exc.value.detail['code'] == 'VEHICLE_NOT_FOUND'
    assert queries == [{'id': 'vehicle-b', 'customer_id': 'customer-a'}]


@pytest.mark.parametrize('local',[False,True])
def test_document_upload_remains_quarantined_until_durable_worker_scans(monkeypatch,tmp_path,local):
    from unittest.mock import AsyncMock
    import file_scan_worker
    payload=b'%PDF-1.7\nexample'
    inserts=AsyncMock()
    queue=AsyncMock()
    monkeypatch.setenv('STORAGE_APP_NAME','test')
    if local:monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    else:monkeypatch.delenv('PRIVATE_FILE_STORAGE_ROOT',raising=False)
    monkeypatch.setattr(customer360_documents,'authorize',AsyncMock())
    monkeypatch.setattr(customer360_documents,'staff',lambda user:True)
    monkeypatch.setattr(customer360_documents,'rate_limit',AsyncMock())
    monkeypatch.setattr(customer360_documents,'audit',AsyncMock())
    monkeypatch.setattr(customer360_documents,'put_object',lambda *args:{'path':'test/private/object'})
    monkeypatch.setattr(customer360_documents,'db',SimpleNamespace(
        customer_documents=SimpleNamespace(insert_one=inserts)))
    monkeypatch.setattr(file_scan_worker,'enqueue_asset_scan',queue)
    result=asyncio.run(customer360_documents.upload_document(
        'customer-a',UploadFile(filename='invoice.pdf',file=BytesIO(payload)),
        'invoice','customer',None,{'id':'staff-1'}))
    assert result['status']=='quarantined'
    assert 'storage_path' not in result and 'sha256' not in result
    assert inserts.await_args.args[0]['status']=='quarantined'
    queue.assert_awaited_once_with(result['id'],asset_kind='customer_document')
    if local:
        from private_file_storage import read_private_file
        assert read_private_file(inserts.await_args.args[0]['storage_path'])==payload


def test_vehicle_photos_allow_webp_without_accepting_other_binary_formats():
    validate_document_link('vehicle_photo','customer','vehicle-1','.webp')
    with pytest.raises(HTTPException):
        validate_document_link('vehicle_photo','customer','vehicle-1','.gif')


@pytest.mark.parametrize('payload',[b'hello\x00binary',b'\xff\xfeinvalid-text'])
def test_customer_document_text_rejects_binary_before_storage(monkeypatch,payload):
    async def permit(*args,**kwargs):return None
    monkeypatch.setattr(customer360_documents,'authorize',permit)
    monkeypatch.setattr(customer360_documents,'staff',lambda user:True)
    monkeypatch.setattr(customer360_documents,'rate_limit',permit)
    monkeypatch.setattr(customer360_documents,'put_object',
        lambda *args:pytest.fail('Invalid document must not reach storage'))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(customer360_documents.upload_document(
            'customer-a',UploadFile(filename='diagnostic.txt',file=BytesIO(payload)),
            'other','staff',None,{'id':'staff-1'}))
    assert exc.value.status_code==422
    assert exc.value.detail['code']=='FILE_TYPE_REJECTED'


def test_customer_document_requires_configured_storage_namespace(monkeypatch):
    async def permit(*args,**kwargs):return None
    monkeypatch.setattr(customer360_documents,'authorize',permit)
    monkeypatch.setattr(customer360_documents,'staff',lambda user:True)
    monkeypatch.setattr(customer360_documents,'rate_limit',permit)
    monkeypatch.delenv('STORAGE_APP_NAME',raising=False)
    monkeypatch.delenv('PRIVATE_FILE_STORAGE_ROOT',raising=False)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(customer360_documents.upload_document(
            'customer-a',UploadFile(filename='document.txt',file=BytesIO(b'valid text')),
            'other','staff',None,{'id':'staff-1'}))
    assert exc.value.status_code==503
    assert exc.value.detail['code']=='STORAGE_NOT_CONFIGURED'
