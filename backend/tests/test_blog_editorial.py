"""Reviewed Blog entries share the editorial snapshot and category reference contract."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_blog_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import editorial
from editorial import EDITABLE, PREFIX, Entry, validate_blog_category


def test_blog_content_uses_stable_paths_and_snapshots_category_ids():
    post = Entry(title={'en': 'Workshop guide', 'el': 'Οδηγός'}, slug='workshop-guide', category_id='category-1')
    assert PREFIX['blog_posts'] == '/blog/'
    assert PREFIX['blog_categories'] == '/blog/category/'
    assert post.category_id == 'category-1'
    assert 'category_id' in EDITABLE


def test_blog_post_category_must_exist(monkeypatch):
    class BlogCategories:
        async def find_one(self, *_args, **_kwargs):
            return None

    monkeypatch.setattr(editorial, 'db', SimpleNamespace(blog_categories=BlogCategories()))
    with pytest.raises(HTTPException) as error:
        asyncio.run(validate_blog_category({'category_id': 'missing'}))
    assert error.value.status_code == 422


def test_published_blog_post_requires_its_category_to_be_published(monkeypatch):
    class BlogCategories:
        async def find_one(self, *_args, **_kwargs):
            return {'id': 'category-1', 'publication': None}

    monkeypatch.setattr(editorial, 'db', SimpleNamespace(blog_categories=BlogCategories()))
    with pytest.raises(HTTPException) as error:
        asyncio.run(validate_blog_category({'category_id': 'category-1'}, publishing=True))
    assert error.value.status_code == 409
