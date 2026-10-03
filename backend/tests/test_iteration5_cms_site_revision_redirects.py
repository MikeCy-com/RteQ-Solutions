"""Iteration 5 verification: CMS site review, redirects/SEO, media, and customer-remote safeguards."""

import io
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
import requests
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from PIL import Image
from pymongo import MongoClient


def _read_env(path: str) -> dict:
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


FRONT_ENV = _read_env("/app/frontend/.env")
BACK_ENV = _read_env("/app/backend/.env")
BASE_URL = FRONT_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"
APP_ORIGIN = (BACK_ENV.get("APP_ORIGIN") or "").rstrip("/")
BOOTSTRAP_TOKEN = BACK_ENV.get("BOOTSTRAP_TOKEN") or ""
OWNER_EMAIL = (BACK_ENV.get("OWNER_EMAIL") or "").lower()


def _mut_headers(csrf: str):
    return {"Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": APP_ORIGIN}


@pytest.fixture(scope="session")
def state():
    suffix = uuid.uuid4().hex[:8]
    return {
        "suffix": suffix,
        "owner_password": f"QaOwner!{uuid.uuid4().hex[:20]}",
        "owner_csrf": "",
        "owner_user_id": None,
        "marketing": {},
        "customers": {},
        "site_original": None,
        "site_original_version": None,
        "created": {
            "users": [],
            "sessions": [],
            "auth_challenges": [],
            "customers": [],
            "wallets": [],
            "articles": [],
            "redirects": [],
            "media": [],
            "devices": [],
            "tickets": [],
            "remote": [],
            "entitlements": [],
        },
    }


@pytest.fixture(scope="session")
def owner_session(state):
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})

    setup_status = s.get(f"{API}/auth/setup-status", timeout=30)
    assert setup_status.status_code == 200
    if setup_status.json()["setup_required"] is not True:
        pytest.skip("Owner bootstrap already claimed and non-secret owner password is unavailable.")

    setup_resp = s.post(
        f"{API}/auth/setup",
        json={"token": BOOTSTRAP_TOKEN, "name": "QA Owner Validation", "password": state["owner_password"]},
        timeout=30,
    )
    assert setup_resp.status_code == 200
    challenge = setup_resp.json()
    code = pyotp.TOTP(challenge["secret"]).now()
    mfa_resp = s.post(f"{API}/auth/mfa", json={"challenge": challenge["challenge"], "code": code}, timeout=30)
    assert mfa_resp.status_code == 200
    state["owner_csrf"] = mfa_resp.json()["csrf"]

    me = s.get(f"{API}/auth/me", timeout=30)
    assert me.status_code == 200
    user = me.json()["user"]
    assert user["email"] == OWNER_EMAIL
    state["owner_user_id"] = user["id"]
    state["owner_http"] = s
    state["created"]["users"].append(user["id"])

    # Save original site snapshot so tests can restore exactly.
    site = s.get(f"{API}/cms/site", timeout=30)
    assert site.status_code == 200
    state["site_original"] = site.json()["data"]
    state["site_original_version"] = state["site_original"]["version"]

    mongo = MongoClient(BACK_ENV["MONGO_URL"])
    db = mongo[BACK_ENV["DB_NAME"]]
    state["created"]["sessions"].extend([x["id"] for x in db.sessions.find({"user_id": user["id"]}, {"_id": 0, "id": 1})])
    state["created"]["auth_challenges"].extend([x["id"] for x in db.auth_challenges.find({"user_id": user["id"]}, {"_id": 0, "id": 1})])
    mongo.close()
    return s


def _register_customer(email: str, password: str, language: str):
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    payload = {
        "name": "QA Customer",
        "email": email,
        "password": password,
        "business_name": "QA Business",
        "language": language,
    }
    r = None
    for _ in range(3):
        r = s.post(f"{API}/auth/register", json=payload, timeout=30)
        if r.status_code != 429:
            break
        time.sleep(3)
    assert r is not None
    if r.status_code == 429:
        pytest.skip("Registration rate-limited by backend.")
    assert r.status_code == 200
    data = r.json()
    s.headers.update({"X-CSRF-Token": data["csrf"], "Origin": APP_ORIGIN})
    return s, data


@pytest.fixture(scope="session")
def marketing_session(owner_session, state):
    mongo = MongoClient(BACK_ENV["MONGO_URL"])
    db = mongo[BACK_ENV["DB_NAME"]]
    hasher = PasswordHasher()
    crypto = Fernet(BACK_ENV["ENCRYPTION_KEY"].encode())

    email = f"qa.iter5.marketing.{state['suffix']}@example.com"
    password = f"QaMkt!{uuid.uuid4().hex[:16]}"
    secret = pyotp.random_base32()
    user_id = f"qa-marketing-{state['suffix']}"
    row = {
        "id": user_id,
        "name": "QA Marketing",
        "email": email,
        "password_hash": hasher.hash(password),
        "roles": ["marketing"],
        "grants": [],
        "denials": [],
        "status": "active",
        "language": "en",
        "customer_ids": [],
        "organization_id": "rteq",
        "mfa_enabled": True,
        "mfa_secret": crypto.encrypt(secret.encode()).decode(),
        "bootstrap_owner": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "record_version": 1,
    }
    db.users.insert_one(row)
    state["created"]["users"].append(user_id)
    mongo.close()

    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    login = s.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert login.status_code == 200
    challenge = login.json()["challenge"]
    code = pyotp.TOTP(secret).now()
    mfa = s.post(f"{API}/auth/mfa", json={"challenge": challenge, "code": code}, timeout=30)
    assert mfa.status_code == 200
    csrf = mfa.json()["csrf"]
    s.headers.update({"X-CSRF-Token": csrf, "Origin": APP_ORIGIN})

    state["marketing"] = {"session": s, "csrf": csrf, "email": email}
    return s


@pytest.fixture(scope="session")
def customer_bundle(state):
    suffix = state["suffix"]
    a_email = f"qa.iter5.a.{suffix}@example.com"
    b_email = f"qa.iter5.b.{suffix}@example.com"
    a_session, a_data = _register_customer(a_email, f"QaCustA!{uuid.uuid4().hex[:16]}", "en")
    b_session, b_data = _register_customer(b_email, f"QaCustB!{uuid.uuid4().hex[:16]}", "el")

    a_customer_id = a_data["user"]["customer_ids"][0]
    b_customer_id = b_data["user"]["customer_ids"][0]
    state["created"]["users"].extend([a_data["user"]["id"], b_data["user"]["id"]])
    state["created"]["customers"].extend([a_customer_id, b_customer_id])
    state["created"]["wallets"].extend([a_customer_id, b_customer_id])

    state["customers"] = {
        "a": {"session": a_session, "user": a_data["user"]},
        "b": {"session": b_session, "user": b_data["user"]},
    }
    return state["customers"]


def test_site_draft_review_publish_and_restore(owner_session, state):
    h = _mut_headers(state["owner_csrf"])
    site = owner_session.get(f"{API}/cms/site", timeout=30)
    assert site.status_code == 200
    draft = site.json()
    original = draft["data"]

    # Edit homepage hero title and save draft.
    updated = original.copy()
    updated["composition"] = dict(original["composition"])
    updated["composition"]["sections"] = [dict(x) for x in original["composition"]["sections"]]
    hero = next(x for x in updated["composition"]["sections"] if x.get("kind") == "hero")
    hero["title"] = dict(hero.get("title") or {})
    old_title = hero["title"].get("en", "")
    new_title = f"QA Iter5 Title {state['suffix']}"
    hero["title"]["en"] = new_title

    save = owner_session.put(
        f"{API}/cms/site",
        json={"revision": draft["revision"], "data": updated},
        headers=h,
        timeout=30,
    )
    assert save.status_code == 200
    saved = save.json()
    assert saved["workflow"] == "draft"

    # Public remains unchanged until publish.
    pub_before = requests.get(f"{BASE_URL}/", timeout=30)
    assert pub_before.status_code == 200
    assert new_title not in pub_before.text

    submit = owner_session.post(
        f"{API}/cms/site/review",
        json={"action": "submit", "revision": saved["revision"], "reason": "QA submit site change"},
        headers=h,
        timeout=30,
    )
    assert submit.status_code == 200
    publish = owner_session.post(
        f"{API}/cms/site/review",
        json={"action": "publish", "revision": submit.json()["revision"], "reason": "QA publish site change"},
        headers=h,
        timeout=30,
    )
    assert publish.status_code == 200

    pub_after = requests.get(f"{BASE_URL}/", timeout=30)
    assert pub_after.status_code == 200
    assert new_title in pub_after.text

    # Restore original through same draft/review/publish workflow.
    live_now = owner_session.get(f"{API}/cms/site", timeout=30).json()
    restore_save = owner_session.put(
        f"{API}/cms/site",
        json={"revision": live_now["revision"], "data": state["site_original"]},
        headers=h,
        timeout=30,
    )
    assert restore_save.status_code == 200
    rs = restore_save.json()
    rs_submit = owner_session.post(
        f"{API}/cms/site/review",
        json={"action": "submit", "revision": rs["revision"], "reason": "QA restore submit"},
        headers=h,
        timeout=30,
    )
    assert rs_submit.status_code == 200
    rs_publish = owner_session.post(
        f"{API}/cms/site/review",
        json={"action": "publish", "revision": rs_submit.json()["revision"], "reason": "QA restore publish"},
        headers=h,
        timeout=30,
    )
    assert rs_publish.status_code == 200

    pub_restored = requests.get(f"{BASE_URL}/", timeout=30)
    assert pub_restored.status_code == 200
    assert old_title in pub_restored.text or old_title == ""
    assert new_title not in pub_restored.text


def _create_publish_article(owner_session, state, slug: str, title_en: str, noindex: bool = False):
    h = _mut_headers(state["owner_csrf"])
    create = owner_session.post(
        f"{API}/cms/entries/articles",
        json={
            "title": {"en": title_en, "el": "QA άρθρο"},
            "slug": slug,
            "description": {"en": "desc", "el": "περιγραφή"},
            "body": {"en": "body", "el": "κείμενο"},
            "image": "",
            "alt": {"en": "alt", "el": "alt el"},
            "seo_title": {"en": "", "el": ""},
            "seo_description": {"en": "", "el": ""},
            "noindex": noindex,
            "category": "service-overviews",
            "source_url": "https://rteqsolutions.com/",
            "price_minor": 0,
            "sku": "",
            "brand": "",
            "purchase_mode": "enquiry",
            "order": 1,
            "tags": ["qa"],
            "revision": 1,
        },
        headers=h,
        timeout=30,
    )
    assert create.status_code == 200
    row = create.json()
    state["created"]["articles"].append(row["id"])

    submit = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "submit", "revision": row["revision"], "reason": "QA submit"},
        headers=h,
        timeout=30,
    )
    assert submit.status_code == 200
    publish = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "publish", "revision": submit.json()["revision"], "reason": "QA publish"},
        headers=h,
        timeout=30,
    )
    assert publish.status_code == 200
    return publish.json()


def test_article_revision_visibility_history_and_restore(owner_session, state):
    slug = f"qa-iter5-article-{state['suffix']}"
    row = _create_publish_article(owner_session, state, slug, "QA Iter5 Article")

    live = requests.get(f"{API}/public/content/articles/{slug}", timeout=30)
    assert live.status_code == 200
    assert live.json()["slug"] == slug

    # Save draft after publish: public must keep old body until republished.
    h = _mut_headers(state["owner_csrf"])
    updated = {
        "title": row["title"],
        "slug": row["slug"],
        "description": row["description"],
        "body": {"en": "NEW DRAFT BODY NOT LIVE", "el": "ΝΕΟ ΠΡΟΣΧΕΔΙΟ"},
        "image": row["image"],
        "alt": row["alt"],
        "seo_title": row["seo_title"],
        "seo_description": row["seo_description"],
        "noindex": row["noindex"],
        "category": row["category"],
        "source_url": row["source_url"],
        "price_minor": row["price_minor"],
        "sku": row["sku"],
        "brand": row["brand"],
        "purchase_mode": row["purchase_mode"],
        "order": row["order"],
        "tags": row["tags"],
        "revision": row["revision"],
    }
    save = owner_session.put(f"{API}/cms/entries/articles/{row['id']}", json=updated, headers=h, timeout=30)
    assert save.status_code == 200
    draft = save.json()
    assert draft["workflow"] == "draft"

    still_live = requests.get(f"{API}/public/content/articles/{slug}", timeout=30)
    assert still_live.status_code == 200
    assert still_live.json()["body"]["en"] == "body"

    history = owner_session.get(f"{API}/cms/entries/articles/{row['id']}/history", timeout=30)
    assert history.status_code == 200
    hist = history.json()
    assert len(hist) >= 1

    restore = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/restore",
        json={"revision_id": hist[0]["id"], "current_revision": draft["revision"]},
        headers=h,
        timeout=30,
    )
    assert restore.status_code == 200
    restored = restore.json()
    assert restored["workflow"] == "draft"


def test_marketing_cannot_publish_and_legacy_stays_410(marketing_session, state):
    # marketing has cms.write but no cms.publish
    create = marketing_session.post(
        f"{API}/cms/entries/articles",
        json={
            "title": {"en": "QA MKT", "el": "QA MKT"},
            "slug": f"qa-mkt-{state['suffix']}",
            "description": {"en": "desc", "el": "desc"},
            "body": {"en": "body", "el": "body"},
            "image": "",
            "alt": {"en": "alt", "el": "alt"},
            "seo_title": {"en": "", "el": ""},
            "seo_description": {"en": "", "el": ""},
            "noindex": False,
            "category": "service-overviews",
            "source_url": "https://rteqsolutions.com/",
            "price_minor": 0,
            "sku": "",
            "brand": "",
            "purchase_mode": "enquiry",
            "order": 1,
            "tags": [],
            "revision": 1,
        },
        timeout=30,
    )
    assert create.status_code == 200
    row = create.json()
    state["created"]["articles"].append(row["id"])

    submit = marketing_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "submit", "revision": row["revision"], "reason": "submit"},
        timeout=30,
    )
    assert submit.status_code == 200

    publish = marketing_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "publish", "revision": submit.json()["revision"], "reason": "publish attempt"},
        timeout=30,
    )
    assert publish.status_code == 403

    legacy = marketing_session.post(
        f"{API}/cms/pages",
        json={
            "title": {"en": "x", "el": "x"},
            "slug": "qa-legacy-iter5",
            "body": {"en": "x", "el": "x"},
            "status": "draft",
            "image": "",
            "seo_title": {"en": "", "el": ""},
            "seo_description": {"en": "", "el": ""},
        },
        timeout=30,
    )
    assert legacy.status_code == 410


def test_slug_rename_redirects_and_manual_redirects(owner_session, state):
    h = _mut_headers(state["owner_csrf"])
    old_slug = f"qa-iter5-redir-old-{state['suffix']}"
    new_slug = f"qa-iter5-redir-new-{state['suffix']}"
    row = _create_publish_article(owner_session, state, old_slug, "QA Redirect Article")

    # Draft-only slug change must not redirect.
    payload = {
        "title": row["title"],
        "slug": new_slug,
        "description": row["description"],
        "body": row["body"],
        "image": row["image"],
        "alt": row["alt"],
        "seo_title": row["seo_title"],
        "seo_description": row["seo_description"],
        "noindex": row["noindex"],
        "category": row["category"],
        "source_url": row["source_url"],
        "price_minor": row["price_minor"],
        "sku": row["sku"],
        "brand": row["brand"],
        "purchase_mode": row["purchase_mode"],
        "order": row["order"],
        "tags": row["tags"],
        "revision": row["revision"],
    }
    save = owner_session.put(f"{API}/cms/entries/articles/{row['id']}", json=payload, headers=h, timeout=30)
    assert save.status_code == 200
    draft = save.json()

    old_draft_url = requests.get(f"{BASE_URL}/knowledge/{old_slug}", allow_redirects=False, timeout=30)
    assert old_draft_url.status_code == 200
    new_draft_url = requests.get(f"{BASE_URL}/knowledge/{new_slug}", allow_redirects=False, timeout=30)
    assert new_draft_url.status_code == 404

    submit = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "submit", "revision": draft["revision"], "reason": "slug submit"},
        headers=h,
        timeout=30,
    )
    assert submit.status_code == 200
    publish = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "publish", "revision": submit.json()["revision"], "reason": "slug publish"},
        headers=h,
        timeout=30,
    )
    assert publish.status_code == 200

    en_redirect = requests.get(f"{BASE_URL}/knowledge/{old_slug}", allow_redirects=False, timeout=30)
    el_redirect = requests.get(f"{BASE_URL}/el/knowledge/{old_slug}", allow_redirects=False, timeout=30)
    assert en_redirect.status_code == 301
    assert en_redirect.headers.get("location", "").endswith(f"/knowledge/{new_slug}")
    assert el_redirect.status_code == 301
    state['created']['redirects'].extend([f'/knowledge/{old_slug}',f'/el/knowledge/{old_slug}'])
    assert el_redirect.headers.get("location", "").endswith(f"/el/knowledge/{new_slug}")

    # Manual redirects: valid 301 + 302, plus loop/protected rejection.
    p301 = f"/qa-301-{state['suffix']}"
    p302 = f"/qa-302-{state['suffix']}"
    r301 = owner_session.post(
        f"{API}/cms/redirects",
        json={"old_path": p301, "destination": f"/knowledge/{new_slug}", "status": 301, "active": True},
        headers=h,
        timeout=30,
    )
    assert r301.status_code == 200
    state["created"]["redirects"].append(p301)
    r302 = owner_session.post(
        f"{API}/cms/redirects",
        json={"old_path": p302, "destination": f"/knowledge/{new_slug}", "status": 302, "active": True},
        headers=h,
        timeout=30,
    )
    assert r302.status_code == 200
    state["created"]["redirects"].append(p302)

    assert requests.get(f"{BASE_URL}{p301}", allow_redirects=False, timeout=30).status_code == 301
    assert requests.get(f"{BASE_URL}{p302}", allow_redirects=False, timeout=30).status_code == 302

    bad_loop = owner_session.post(
        f"{API}/cms/redirects",
        json={"old_path": "/qa-loop-a", "destination": "/qa-loop-a", "status": 301, "active": True},
        headers=h,
        timeout=30,
    )
    assert bad_loop.status_code == 422
    bad_protected = owner_session.post(
        f"{API}/cms/redirects",
        json={"old_path": "/api/x", "destination": "/knowledge/x", "status": 301, "active": True},
        headers=h,
        timeout=30,
    )
    assert bad_protected.status_code == 422


def test_seo_html_tags_noindex_and_sitemap(owner_session, state):
    # Check canonical/hreflang/OG/JSONLD and escaped body in raw HTML.
    slug = f"qa-seo-escape-{state['suffix']}"
    _create_publish_article(owner_session, state, slug, 'QA "Quotes" & Ampersand')
    html = requests.get(f"{BASE_URL}/knowledge/{slug}", timeout=30)
    assert html.status_code == 200
    content = html.text
    assert "rel=\"canonical\"" in content
    assert "hreflang=\"en\"" in content and "hreflang=\"el\"" in content
    assert "property=\"og:title\"" in content
    assert "application/ld+json" in content
    assert "QA &quot;Quotes&quot; &amp; Ampersand" in content

    # Noindex article must be excluded from sitemap.
    noindex_slug = f"qa-noindex-{state['suffix']}"
    _create_publish_article(owner_session, state, noindex_slug, "QA noindex", noindex=True)
    sitemap = requests.get(f"{BASE_URL}/sitemap.xml", timeout=30)
    assert sitemap.status_code == 200
    assert f"/knowledge/{slug}" in sitemap.text
    assert f"/knowledge/{noindex_slug}" not in sitemap.text

    # Page-level noindex override for static route and restore.
    h = _mut_headers(state["owner_csrf"])
    site = owner_session.get(f"{API}/cms/site", timeout=30).json()
    data = site["data"]
    data["composition"] = dict(data["composition"])
    data["composition"]["seo"] = dict(data["composition"]["seo"])
    page_meta = dict(data["composition"]["seo"].get("page_metadata") or {})
    shop_meta = dict(page_meta.get("/shop") or {"title": {"en": "", "el": ""}, "description": {"en": "", "el": ""}, "noindex": False})
    shop_meta["noindex"] = True
    page_meta["/shop"] = shop_meta
    data["composition"]["seo"]["page_metadata"] = page_meta

    save = owner_session.put(f"{API}/cms/site", json={"revision": site["revision"], "data": data}, headers=h, timeout=30)
    assert save.status_code == 200
    submit = owner_session.post(f"{API}/cms/site/review", json={"action": "submit", "revision": save.json()["revision"], "reason": "noindex submit"}, headers=h, timeout=30)
    assert submit.status_code == 200
    publish = owner_session.post(f"{API}/cms/site/review", json={"action": "publish", "revision": submit.json()["revision"], "reason": "noindex publish"}, headers=h, timeout=30)
    assert publish.status_code == 200

    resolve = requests.get(f"{API}/seo/resolve", params={"path": "/shop"}, timeout=30)
    assert resolve.status_code == 200
    assert resolve.json()["noindex"] is True


def test_media_upload_reencode_serve_and_svg_reject(owner_session, state):
    h = _mut_headers(state["owner_csrf"])

    # Use a multipart-safe session (no JSON content-type override).
    media_session = requests.Session()
    media_session.cookies.update(owner_session.cookies)

    png = io.BytesIO()
    Image.new("RGB", (64, 64), color=(255, 120, 0)).save(png, format="PNG")
    png.seek(0)
    up = media_session.post(
        f"{API}/cms/media",
        files={"file": ("qa.png", png.getvalue(), "image/png")},
        headers={"X-CSRF-Token": state["owner_csrf"], "Origin": APP_ORIGIN},
        timeout=30,
    )
    assert up.status_code == 200
    media = up.json()
    state["created"]["media"].append(media["id"])

    served = requests.get(f"{BASE_URL}{media['url']}", timeout=30)
    assert served.status_code == 200
    assert served.headers.get("content-type", "").startswith("image/webp")

    edit = owner_session.put(
        f"{API}/cms/media/{media['id']}",
        json={"name": "QA PNG", "alt": {"en": "qa alt en", "el": "qa alt el"}, "archived": False},
        headers=h,
        timeout=30,
    )
    assert edit.status_code == 200

    # archive QA media only
    arc = owner_session.put(
        f"{API}/cms/media/{media['id']}",
        json={"name": "QA PNG", "alt": {"en": "qa alt en", "el": "qa alt el"}, "archived": True},
        headers=h,
        timeout=30,
    )
    assert arc.status_code == 200
    gone = requests.get(f"{BASE_URL}{media['url']}", timeout=30)
    assert gone.status_code == 404

    svg = owner_session.post(
        f"{API}/cms/media",
        files={"file": ("qa.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><rect width='10' height='10'/></svg>", "image/svg+xml")},
        headers={"X-CSRF-Token": state["owner_csrf"], "Origin": APP_ORIGIN},
        timeout=30,
    )
    assert svg.status_code == 422


def test_customer_own_device_and_remote_states(owner_session, customer_bundle, state):
    h = _mut_headers(state["owner_csrf"])
    cust_a = customer_bundle["a"]
    cust_b = customer_bundle["b"]
    cust_a_id = cust_a["user"]["customer_ids"][0]

    # Customer self-adds own device (not staff-created).
    own_dev = cust_a["session"].post(
        f"{API}/customers/{cust_a_id}/records/devices",
        json={"name": "QA Own Device", "platform": "windows", "teamviewer_id": "tv-own-qa"},
        timeout=30,
    )
    assert own_dev.status_code == 200
    device_id = own_dev.json()["id"]
    state["created"]["devices"].append(device_id)

    start = datetime.now(timezone.utc) - timedelta(days=1)
    end = datetime.now(timezone.utc) + timedelta(days=30)
    ent = owner_session.post(
        f"{API}/customers/{cust_a_id}/records/entitlements",
        json={"name": "QA Entitlement", "starts_at": start.isoformat(), "ends_at": end.isoformat(), "status": "active", "tier": "gold"},
        headers=h,
        timeout=30,
    )
    assert ent.status_code == 200
    state["created"]["entitlements"].append(ent.json()["id"])

    ticket = cust_a["session"].post(
        f"{API}/support/tickets",
        json={"subject": "QA remote issue", "description": "Need attended support", "category": "technical", "priority": "normal"},
        timeout=30,
    )
    assert ticket.status_code == 200
    ticket_id = ticket.json()["id"]
    state["created"]["tickets"].append(ticket_id)

    req = cust_a["session"].post(
        f"{API}/remote/requests",
        json={"ticket_id": ticket_id, "device_id": device_id, "mode": "attended", "purpose": "Investigate issue"},
        timeout=30,
    )
    assert req.status_code == 200
    req_id = req.json()["id"]
    state["created"]["remote"].append(req_id)

    consent = cust_a["session"].post(f"{API}/remote/requests/{req_id}/consent", json={"consent": True, "version": "remote-consent-v1"}, timeout=30)
    assert consent.status_code == 200
    assert consent.json()["state"] == "ready"

    wrong = cust_b["session"].post(f"{API}/remote/requests/{req_id}/consent", json={"consent": True, "version": "remote-consent-v1"}, timeout=30)
    assert wrong.status_code in (403, 404)

    claim = owner_session.post(f"{API}/remote/requests/{req_id}/claim", headers=h, timeout=30)
    assert claim.status_code == 200
    assert claim.json()["state"] == "assigned"
    authz = owner_session.post(f"{API}/remote/requests/{req_id}/authorize", headers=h, timeout=30)
    assert authz.status_code == 200
    assert authz.json()["state"] == "authorized"

    start_block = owner_session.post(f"{API}/remote/requests/{req_id}/start", headers=h, timeout=30)
    assert start_block.status_code == 503
    assert start_block.json()["error"]["code"] == "REMOTE_NOT_CONFIGURED"

    revoke = cust_a["session"].post(f"{API}/remote/requests/{req_id}/revoke", timeout=30)
    assert revoke.status_code == 200


@pytest.fixture(scope="session", autouse=True)
def cleanup(state):
    yield
    # Restore the full original publication AFTER all cases, not just after the
    # first title-edit test. Later SEO/noindex cases also modify the live site.
    s=state.get('owner_http')
    original=state.get('site_original')
    if s and original:
        import copy
        h=_mut_headers(state['owner_csrf'])
        latest=s.get(f'{API}/cms/site',timeout=30)
        if latest.status_code==200:
            saved=s.put(f'{API}/cms/site',json={'revision':latest.json()['revision'],'data':copy.deepcopy(original)},headers=h,timeout=30)
            if saved.status_code==200:
                submitted=s.post(f'{API}/cms/site/review',json={'action':'submit','revision':saved.json()['revision'],'reason':'Restore original site after all QA cases'},headers=h,timeout=30)
                if submitted.status_code==200:
                    restored=s.post(f'{API}/cms/site/review',json={'action':'publish','revision':submitted.json()['revision'],'reason':'Verified complete QA cleanup restore'},headers=h,timeout=30)
                    assert restored.status_code==200, 'Original site restoration must not fail silently.'
    mongo = MongoClient(BACK_ENV["MONGO_URL"])
    db = mongo[BACK_ENV["DB_NAME"]]
    created = state["created"]
    for letter in ('a', 'b'):
        partial=db.users.find_one({'email':f"qa.iter5.{letter}.{state['suffix']}@example.com",'name':'QA Customer'})
        if partial:
            created['users'].append(partial['id'])
            created['customers'].extend(partial.get('customer_ids',[]))
            created['wallets'].extend(partial.get('customer_ids',[]))

    if created["remote"]:
        db.remote_authorizations.delete_many({"id": {"$in": created["remote"]}})
        db.remote_session_events.delete_many({"remote_request_id": {"$in": created["remote"]}})
    if created["tickets"]:
        db.tickets.delete_many({"id": {"$in": created["tickets"]}})
        db.ticket_messages.delete_many({"ticket_id": {"$in": created["tickets"]}})
    if created["devices"]:
        db.devices.delete_many({"id": {"$in": created["devices"]}})
    if created["entitlements"]:
        db.entitlements.delete_many({"id": {"$in": created["entitlements"]}})

    if created["media"]:
        db.media_assets.delete_many({"id": {"$in": created["media"]}})
    if created["articles"]:
        db.articles.delete_many({"id": {"$in": created["articles"]}})
    if created["redirects"]:
        db.redirects.delete_many({"old_path": {"$in": created["redirects"]}})

    # Remove QA site drafts only.
    db.site_drafts.delete_many({"updated_by": state.get("owner_user_id")})

    if created["sessions"]:
        db.sessions.delete_many({"id": {"$in": created["sessions"]}})
    if created["auth_challenges"]:
        db.auth_challenges.delete_many({"id": {"$in": created["auth_challenges"]}})
    if created["users"]:
        db.users.delete_many({"id": {"$in": created["users"]}})
    if created["customers"]:
        db.customers.delete_many({"id": {"$in": created["customers"]}})
    if created["wallets"]:
        db.wallets.delete_many({"customer_id": {"$in": created["wallets"]}})

    mongo.close()
