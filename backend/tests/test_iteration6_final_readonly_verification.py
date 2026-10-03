"""Iteration 6 final read-only verification: public routes, SEO, and QA cleanup checks."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import requests
from pymongo import MongoClient


def _read_env_value(file_path: str, key: str) -> str:
    path = Path(file_path)
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        k, v = raw.split("=", 1)
        if k.strip() == key:
            return v.strip().strip('"').strip("'")
    return ""


BASE_URL = (
    _read_env_value("/app/frontend/.env", "REACT_APP_BACKEND_URL")
    or os.environ.get("REACT_APP_BACKEND_URL")
).rstrip("/")

MONGO_URL = os.environ.get("MONGO_URL") or _read_env_value("/app/backend/.env", "MONGO_URL")
DB_NAME = os.environ.get("DB_NAME") or _read_env_value("/app/backend/.env", "DB_NAME")


@pytest.fixture(scope="module")
def http() -> requests.Session:
    if not BASE_URL:
        pytest.skip("REACT_APP_BACKEND_URL is not configured.")
    session = requests.Session()
    session.headers.update({"Accept": "application/json"})
    return session


@pytest.fixture(scope="module")
def db_client():
    if not MONGO_URL or not DB_NAME:
        pytest.skip("MONGO_URL/DB_NAME not configured for read-only DB inspection.")
    client = MongoClient(MONGO_URL)
    try:
        yield client[DB_NAME]
    finally:
        client.close()


def test_setup_required_true(http: requests.Session):
    r = http.get(f"{BASE_URL}/api/v1/auth/setup-status", timeout=20)
    assert r.status_code == 200
    data = r.json()
    assert data["setup_required"] is True


def test_shop_public_products_empty(http: requests.Session):
    r = http.get(f"{BASE_URL}/api/v1/public/content/products", timeout=20)
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert len(data) == 0


def test_public_service_summary_articles_present(http: requests.Session):
    r = http.get(f"{BASE_URL}/api/v1/public/content/articles?limit=20", timeout=20)
    assert r.status_code == 200
    rows = r.json()
    assert isinstance(rows, list)
    assert len(rows) >= 3
    titles = {((x.get("title") or {}).get("en") or "").strip() for x in rows}
    assert {"ECU File Services", "Remote Technical Support", "Tools & Software"}.issubset(titles)


def test_no_qa_strings_in_public_articles(http: requests.Session):
    r = http.get(f"{BASE_URL}/api/v1/public/content/articles?limit=100", timeout=20)
    assert r.status_code == 200
    rows = r.json()
    for row in rows:
        slug = (row.get("slug") or "").lower()
        title_en = ((row.get("title") or {}).get("en") or "").lower()
        assert "qa" not in slug
        assert "qa" not in title_en


def test_seo_global_noindex_and_shop_override(http: requests.Session):
    r = http.get(f"{BASE_URL}/api/v1/public/config", timeout=20)
    assert r.status_code == 200
    cfg = r.json()
    seo = cfg["composition"]["seo"]
    assert seo["index_enabled"] is False
    shop_meta = seo.get("page_metadata", {}).get("/shop", {})
    assert shop_meta.get("noindex", False) is False


def test_robots_and_sitemap_live(http: requests.Session):
    robots = http.get(f"{BASE_URL}/robots.txt", timeout=20)
    assert robots.status_code == 200
    assert "Sitemap:" in robots.text
    assert "Disallow: /" in robots.text

    sitemap = http.get(f"{BASE_URL}/sitemap.xml", timeout=20)
    assert sitemap.status_code == 200
    assert "<urlset" in sitemap.text
    assert "/shop" in sitemap.text
    assert "/knowledge" in sitemap.text
    assert "qa" not in sitemap.text.lower()


def test_raw_html_shop_has_title_canonical_hreflang(http: requests.Session):
    r = requests.get(
        f"{BASE_URL}/shop",
        headers={"Accept": "text/html", "User-Agent": "Mozilla/5.0"},
        timeout=20,
    )
    assert r.status_code == 200
    html = r.text.lower()
    assert "<title>" in html
    assert 'rel="canonical"' in html
    assert 'hreflang="en"' in html
    assert 'hreflang="el"' in html


def test_unknown_path_404(http: requests.Session):
    r = http.get(f"{BASE_URL}/this-path-should-not-exist-final-check", timeout=20)
    assert r.status_code == 404


def test_db_no_qa_users(db_client):
    qa_count = db_client.users.count_documents(
        {
            "$or": [
                {"email": {"$regex": r"^qa\\.", "$options": "i"}},
                {"email": {"$regex": r"iter4", "$options": "i"}},
                {"name": {"$regex": r"\\bqa\\b", "$options": "i"}},
            ]
        }
    )
    assert qa_count == 0


def test_db_no_qa_redirect_paths(db_client):
    bad_redirects = list(
        db_client.redirects.find(
            {
                "$or": [
                    {"old_path": {"$regex": r"qa|iter4|iter5", "$options": "i"}},
                    {"destination": {"$regex": r"qa|iter4|iter5", "$options": "i"}},
                ]
            },
            {"_id": 0, "old_path": 1, "destination": 1},
        )
    )
    assert bad_redirects == []


def test_db_topdon_source_product_kept_as_non_public_draft(db_client):
    candidate = db_client.products.find_one(
        {
            "$or": [
                {"brand": {"$regex": "topdon", "$options": "i"}},
                {"source_url": {"$regex": "topdon", "$options": "i"}},
            ]
        },
        {"_id": 0},
    )
    assert candidate is not None
    assert not candidate.get("publication")
    workflow = (candidate.get("workflow") or "").lower()
    assert workflow in {"", "draft", "changes_requested", "in_review", "archived", "published"}


def test_db_no_published_qa_articles_or_products(db_client):
    qa_articles = list(
        db_client.articles.find(
            {
                "publication": {"$type": "object"},
                "$or": [
                    {"publication.slug": {"$regex": "qa", "$options": "i"}},
                    {"publication.title.en": {"$regex": r"\\bqa\\b", "$options": "i"}},
                ],
            },
            {"_id": 0, "id": 1},
        )
    )
    qa_products = list(
        db_client.products.find(
            {
                "publication": {"$type": "object"},
                "$or": [
                    {"publication.slug": {"$regex": "qa", "$options": "i"}},
                    {"publication.title.en": {"$regex": r"\\bqa\\b", "$options": "i"}},
                ],
            },
            {"_id": 0, "id": 1},
        )
    )
    assert qa_articles == []
    assert qa_products == []
