"""Legacy training outlines are imported as editable, unpublished drafts."""
import asyncio
import copy
import os
from types import SimpleNamespace

from pymongo.errors import DuplicateKeyError

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_training_archive_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import training_archive_migration


class MemoryTraining:
    def __init__(self, rows=None, race_slug=None):
        self.rows = list(rows or [])
        self.race_slug = race_slug

    async def find_one(self, query, _projection=None):
        return next((row for row in self.rows
                     if row.get('slug') == query.get('slug') or row.get('id') == query.get('id')), None)

    async def update_one(self, query, update, upsert=False):
        existing = next((row for row in self.rows
                         if row.get('slug') == query.get('slug') or row.get('id') == query.get('id')), None)
        if existing:
            return SimpleNamespace(matched_count=1, upserted_id=None)
        if not upsert:
            return SimpleNamespace(matched_count=0, upserted_id=None)
        row = copy.deepcopy(update['$setOnInsert'])
        self.rows.append(row)
        if self.race_slug == row.get('slug'):
            self.race_slug = None
            raise DuplicateKeyError('simulated concurrent training slug insert')
        return SimpleNamespace(matched_count=0, upserted_id=row['id'])


class MemorySchemaVersions:
    def __init__(self):
        self.rows = {}

    async def update_one(self, query, update, upsert=False):
        if query['id'] not in self.rows and upsert:
            self.rows[query['id']] = copy.deepcopy(update['$setOnInsert'])
        return SimpleNamespace(upserted_id=query['id'] if upsert else None)


def test_training_import_is_idempotent_review_only_and_preserves_cms_edits(monkeypatch):
    from initialize import DOMAIN_COLLECTIONS

    assert 'training' in DOMAIN_COLLECTIONS
    existing = {
        'id': 'edited-training', 'slug': 'tool-setup-and-foundations',
        'title': {'en': 'Staff-edited course', 'el': 'Μάθημα με επεξεργασία προσωπικού'},
        'revision': 4, 'workflow': 'in_review',
    }
    training = MemoryTraining([existing], race_slug='guided-training-for-existing-tools')
    versions = MemorySchemaVersions()
    monkeypatch.setattr(
        training_archive_migration,
        'db',
        SimpleNamespace(training=training, schema_versions=versions),
    )

    asyncio.run(training_archive_migration.import_training_drafts())
    asyncio.run(training_archive_migration.import_training_drafts())

    assert len(training.rows) == len(training_archive_migration.TRAINING_DRAFTS) == 3
    assert training.rows[0] == existing
    assert {row['slug'] for row in training.rows[1:]} == {
        entry['slug'] for entry in training_archive_migration.TRAINING_DRAFTS
        if entry['slug'] != existing['slug']
    }
    assert all(row['kind'] == 'training' for row in training.rows[1:])
    assert all(row['workflow'] == 'draft' and row['publication'] is None for row in training.rows[1:])
    assert all('review-required' in row['tags'] for row in training.rows[1:])
    assert 'historical-training-import-v1' in versions.rows


def test_training_draft_copy_is_bilingual_rebranded_and_has_no_unapproved_offer_details():
    assert len(training_archive_migration.TRAINING_DRAFTS) == 3
    for entry in training_archive_migration.TRAINING_DRAFTS:
        for key in ('title', 'description', 'body'):
            assert set(entry[key]) == {'en', 'el'}
        copy_text = ' '.join(
            value
            for key in ('title', 'description', 'body')
            for value in entry[key].values()
        ).casefold()
        assert 'immotool' not in copy_text
        description = entry['description']['en'].casefold()
        assert 'before publication' in description
        assert 'confirm' in description or 'review' in description
        assert 'review-required' in entry['tags']
    advanced = next(entry for entry in training_archive_migration.TRAINING_DRAFTS
                    if entry['slug'] == 'advanced-automotive-electronics')
    assert 'lawful' in advanced['description']['en'].casefold()
    assert 'no certification' in advanced['body']['en'].casefold()
