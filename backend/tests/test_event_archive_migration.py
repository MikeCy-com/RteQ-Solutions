"""Historical CMS events import as idempotent, unpublished review drafts."""
import asyncio
import copy
import os
from types import SimpleNamespace

from pymongo.errors import DuplicateKeyError

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_event_archive_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import event_archive_migration


class MemoryEvents:
    def __init__(self, rows=None, race_slug=None):
        self.rows = list(rows or [])
        self.race_slug = race_slug

    async def find_one(self, query, _projection=None):
        return next((row for row in self.rows if row.get('slug') == query.get('slug')), None)

    async def update_one(self, query, update, upsert=False):
        existing = next((row for row in self.rows if row.get('slug') == query.get('slug')), None)
        if existing:
            return SimpleNamespace(matched_count=1, upserted_id=None)
        if not upsert:
            return SimpleNamespace(matched_count=0, upserted_id=None)
        row = copy.deepcopy(update['$setOnInsert'])
        self.rows.append(row)
        if self.race_slug == query.get('slug'):
            self.race_slug = None
            raise DuplicateKeyError('simulated concurrent event slug insert')
        return SimpleNamespace(matched_count=0, upserted_id=row['id'])


class MemorySchemaVersions:
    def __init__(self):
        self.rows = {}

    async def update_one(self, query, update, upsert=False):
        if query['id'] not in self.rows and upsert:
            self.rows[query['id']] = copy.deepcopy(update['$setOnInsert'])
        return SimpleNamespace(upserted_id=query['id'] if upsert else None)


def test_archive_import_is_idempotent_review_only_and_preserves_existing_edits(monkeypatch):
    existing = {
        'id': 'edited-motor-show', 'slug': 'motor-show-peyia-2024',
        'title': {'en': 'Staff-edited title', 'el': 'Τίτλος από το προσωπικό'},
        'revision': 7, 'workflow': 'in_review',
    }
    events = MemoryEvents([existing], race_slug='thessaloniki-tuning-show-2024')
    versions = MemorySchemaVersions()
    monkeypatch.setattr(event_archive_migration, 'db', SimpleNamespace(events=events, schema_versions=versions))

    asyncio.run(event_archive_migration.import_event_archive())
    asyncio.run(event_archive_migration.import_event_archive())

    assert len(events.rows) == len(event_archive_migration.ARCHIVE_EVENTS) == 5
    assert events.rows[0] == existing
    imported = events.rows[1:]
    assert {row['slug'] for row in imported} == {
        event['slug'] for event in event_archive_migration.ARCHIVE_EVENTS
        if event['slug'] != existing['slug']
    }
    assert all(row['kind'] == 'events' for row in imported)
    assert all(row['workflow'] == 'draft' and row['publication'] is None for row in imported)
    assert all(row['event_status'] == 'completed' for row in imported)
    assert all('review-required' in row['tags'] for row in imported)
    assert all('Verify RTEQ involvement' in row['review_note'] for row in imported)
    assert 'historical-events-import-v1' in versions.rows


def test_historical_event_copy_is_bilingual_and_does_not_expose_old_brand():
    assert len(event_archive_migration.ARCHIVE_EVENTS) == 5
    for event in event_archive_migration.ARCHIVE_EVENTS:
        for key in ('title', 'description', 'body', 'venue', 'event_organizer'):
            assert set(event[key]) == {'en', 'el'}
        public_copy = ' '.join(
            value
            for key in ('title', 'description', 'body')
            for value in event[key].values()
        )
        assert 'immotool' not in public_copy.casefold()
        assert event['event_starts_at']
        assert event['event_ends_at']
