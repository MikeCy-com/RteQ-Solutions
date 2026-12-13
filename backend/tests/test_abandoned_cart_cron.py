"""Fail-closed and idempotent boundary tests for the abandoned-cart scheduler."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_abandoned_cart_cron_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import shop_assistance


class FakeRequest:
    def __init__(self, headers=None, body=None):
        self.headers = headers or {}
        self._body = body or {}

    async def json(self):
        return self._body


class FakeBackground:
    def __init__(self):
        self.tasks = []

    def add_task(self, fn, *args):
        self.tasks.append((fn, args))


def test_abandoned_cart_cron_returns_service_unavailable_without_secret(monkeypatch):
    async def run():
        monkeypatch.delenv('WEBHOOK_CRON_SECRET', raising=False)
        with pytest.raises(HTTPException) as error:
            await shop_assistance.abandoned_cart_cron(
                FakeRequest({'authorization': 'Bearer anything'}, {'event': 'schedule.triggered', 'run_id': 'run-1'}),
                FakeBackground(),
            )
        assert error.value.status_code == 503
        assert error.value.detail['code'] == 'SCHEDULER_NOT_CONFIGURED'
    asyncio.run(run())


def test_abandoned_cart_cron_rejects_invalid_bearer_secret(monkeypatch):
    async def run():
        monkeypatch.setenv('WEBHOOK_CRON_SECRET', 'configured-secret')
        with pytest.raises(HTTPException) as error:
            await shop_assistance.abandoned_cart_cron(
                FakeRequest({'authorization': 'Bearer wrong'}, {'event': 'schedule.triggered', 'run_id': 'run-1'}),
                FakeBackground(),
            )
        assert error.value.status_code == 401
        assert error.value.detail['code'] == 'AUTH_REQUIRED'
    asyncio.run(run())


def test_abandoned_cart_cron_queues_only_valid_signed_schedule_envelope(monkeypatch):
    async def run():
        monkeypatch.setenv('WEBHOOK_CRON_SECRET', 'configured-secret')
        insert = AsyncMock()
        ensure_index = AsyncMock()
        monkeypatch.setattr(shop_assistance, 'db', SimpleNamespace(cron_runs=SimpleNamespace(insert_one=insert)))
        monkeypatch.setattr(shop_assistance, 'ensure_unique_sparse_id_index', ensure_index)
        monkeypatch.setattr(shop_assistance, 'document', lambda **values: values)
        request = FakeRequest(
            {'authorization': 'Bearer configured-secret', 'x-webhook-id': 'run-123'},
            {'event': 'schedule.triggered', 'run_id': 'run-123'},
        )
        background = FakeBackground()
        result = await shop_assistance.abandoned_cart_cron(request, background)
        assert result == {'accepted': True}
        ensure_index.assert_awaited_once()
        insert.assert_awaited_once_with({
            'id': 'run-123', 'kind': 'abandoned_cart_notifications', 'state': 'queued',
        })
        assert background.tasks == [(shop_assistance.generate_abandoned_cart_notices, ('run-123',))]
    asyncio.run(run())


def test_abandoned_cart_cron_rejects_wrong_event_envelope_before_queueing(monkeypatch):
    async def run():
        monkeypatch.setenv('WEBHOOK_CRON_SECRET', 'configured-secret')
        insert = AsyncMock()
        monkeypatch.setattr(shop_assistance, 'db', SimpleNamespace(cron_runs=SimpleNamespace(insert_one=insert)))
        request = FakeRequest(
            {'authorization': 'Bearer configured-secret'},
            {'event': 'other.event', 'run_id': 'run-123'},
        )
        with pytest.raises(HTTPException) as error:
            await shop_assistance.abandoned_cart_cron(request, FakeBackground())
        assert error.value.status_code == 400
        assert error.value.detail['code'] == 'INVALID_BODY'
        insert.assert_not_awaited()
    asyncio.run(run())


def test_abandoned_cart_cron_is_idempotent_for_duplicate_run_id(monkeypatch):
    async def run():
        from pymongo.errors import DuplicateKeyError
        monkeypatch.setenv('WEBHOOK_CRON_SECRET', 'configured-secret')

        async def duplicate(*args, **kwargs):
            raise DuplicateKeyError('duplicate run')

        insert = AsyncMock(side_effect=duplicate)
        monkeypatch.setattr(shop_assistance, 'db', SimpleNamespace(cron_runs=SimpleNamespace(insert_one=insert)))
        monkeypatch.setattr(shop_assistance, 'ensure_unique_sparse_id_index', AsyncMock())
        background = FakeBackground()
        result = await shop_assistance.abandoned_cart_cron(
            FakeRequest(
                {'authorization': 'Bearer configured-secret', 'x-webhook-id': 'same-run'},
                {'event': 'schedule.triggered', 'run_id': 'same-run'},
            ),
            background,
        )
        assert result == {'accepted': True, 'duplicate': True}
        assert background.tasks == []
    asyncio.run(run())



def test_abandoned_cart_cron_rejects_mismatched_run_identifiers(monkeypatch):
    async def run():
        monkeypatch.setenv('WEBHOOK_CRON_SECRET', 'configured-secret')
        insert = AsyncMock()
        monkeypatch.setattr(shop_assistance, 'db', SimpleNamespace(cron_runs=SimpleNamespace(insert_one=insert)))
        request = FakeRequest(
            {'authorization': 'Bearer configured-secret', 'x-webhook-id': 'header-run'},
            {'event': 'schedule.triggered', 'run_id': 'payload-run'},
        )
        with pytest.raises(HTTPException) as error:
            await shop_assistance.abandoned_cart_cron(request, FakeBackground())
        assert error.value.status_code == 400
        assert error.value.detail['code'] == 'INVALID_BODY'
        insert.assert_not_awaited()
    asyncio.run(run())
