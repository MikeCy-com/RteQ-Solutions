"""Iteration 16: Shop phase1/2 and catalogue-pricing foundation regression coverage."""

# Modules/features covered: shop_foundation, shop_catalog, shop_taxonomy, shop_pricing, shop_presentation, shop_management

import csv
import io
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
import requests
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient


def _read_env(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"')
    return values


FRONTEND_ENV = _read_env("/app/frontend/.env")
BACKEND_ENV = dotenv_values("/app/backend/.env")
BASE_URL = FRONTEND_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"
APP_ORIGIN = (BACKEND_ENV.get("APP_ORIGIN") or "").rstrip("/")


def _headers(csrf: str | None = None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if csrf:
        headers["X-CSRF-Token"] = csrf
        headers["Origin"] = APP_ORIGIN
    return headers


def _totp_secret() -> str:
    with open("/tmp/iteration7_ui_state.json", "r", encoding="utf-8") as handle:
        return json.load(handle)["secret"]


def _login(session: requests.Session, email: str, password: str, secret: str | None = None) -> dict:
    for _ in range(3):
        login = session.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
        assert login.status_code == 200, login.text
        data = login.json()
        if data.get("mfa_required"):
            assert secret, "MFA secret required"
            verified = False
            for _attempt in range(4):
                code = pyotp.TOTP(secret).now()
                verify = session.post(
                    f"{API}/auth/mfa",
                    json={"challenge": data["challenge"], "code": code},
                    timeout=30,
                )
                if verify.status_code == 200:
                    data = verify.json()
                    verified = True
                    break
                err = verify.json().get("error", {}).get("code")
                if err == "CODE_USED":
                    time.sleep(31)
                    continue
                if err == "CHALLENGE_EXPIRED":
                    break
                assert verify.status_code == 200, verify.text
            if not verified or not data.get("user"):
                continue
        assert data.get("user")
        assert isinstance(data.get("csrf"), str) and data["csrf"]
        return data
    raise AssertionError("Unable to login after retries")


@pytest.fixture(scope="module")
def shop_state():
    """Seed isolated QA users and store ids for cleanup and role-gated checks."""
    mongo = MongoClient(BACKEND_ENV["MONGO_URL"])
    db = mongo[BACKEND_ENV["DB_NAME"]]
    run = uuid.uuid4().hex[:8]
    ph = PasswordHasher()
    crypto = Fernet((BACKEND_ENV.get("ENCRYPTION_KEY") or "").encode())
    now_iso = datetime.now(timezone.utc).isoformat()

    users: dict[str, dict] = {}

    def create_user(key: str, roles: list[str], grants: list[str] | None = None, denials: list[str] | None = None, mfa: bool = False):
        user_id = f"qa-it16-{key}-{run}"
        email = f"qa.it16.{key}.{run}@example.com"
        password = f"Qa!It16{key[:4]}{run}Strong123"
        secret = pyotp.random_base32() if mfa else None
        doc = {
            "id": user_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA IT16 {key}",
            "email": email,
            "password_hash": ph.hash(password),
            "roles": roles,
            "grants": grants or [],
            "denials": denials or [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": mfa,
            "security_version": 0,
        }
        if secret:
            doc["mfa_secret"] = crypto.encrypt(secret.encode()).decode()
        db.users.insert_one(doc)
        users[key] = {"id": user_id, "email": email, "password": password, "secret": secret}

    create_user("admin_audit", ["admin"], mfa=True)
    create_user(
        "catalog_only",
        ["marketing"],
        grants=["shop.products.view", "shop.products.create", "shop.products.edit"],
        denials=["shop.pricing.edit", "shop.inventory.adjust", "shop.cost.view", "shop.products.publish"],
        mfa=True,
    )
    create_user("finance_read", ["finance"], mfa=True)
    create_user("dealer_user", ["dealer"], grants=["shop.pricing.view"], mfa=True)

    state = {
        "run": run,
        "db": db,
        "mongo": mongo,
        "users": users,
        "created_product_ids": [],
        "created_license_ids": [],
        "created_category_ids": [],
        "created_collection_ids": [],
        "created_rule_ids": [],
    }
    yield state

    for pid in state["created_product_ids"]:
        db.products.delete_one({"id": pid})
        db.product_revisions.delete_many({"product_id": pid})
    for lid in state["created_license_ids"]:
        db.license_definitions.delete_one({"id": lid})
    for cid in state["created_category_ids"]:
        db.product_categories.delete_one({"id": cid})
    for cid in state["created_collection_ids"]:
        db.product_collections.delete_one({"id": cid})
    for rid in state["created_rule_ids"]:
        db.price_rules.delete_one({"id": rid})

    db.users.delete_many({"id": {"$regex": f"^qa-it16-.*-{run}$"}})
    db.sessions.delete_many({"user_id": {"$regex": f"^qa-it16-.*-{run}$"}})
    db.auth_challenges.delete_many({"user_id": {"$regex": f"^qa-it16-.*-{run}$"}})
    db.mfa_replays.delete_many({"key": {"$regex": f"qa-it16|{run}"}})
    mongo.close()


@pytest.fixture(scope="module")
def superadmin_session():
    creds = {
        "email": "qa.it7.ui.superadmin.cd8121ec@example.com",
        "password": "Qa!UIcd8121ecStrongPass123",
        "secret": _totp_secret(),
    }
    session = requests.Session()
    auth = _login(session, creds["email"], creds["password"], creds["secret"])
    return session, auth["csrf"], auth["user"]


@pytest.fixture(scope="module")
def role_sessions(shop_state):
    sessions = {}
    for key, user in shop_state["users"].items():
        sessions[key] = _session_for(user)
    return sessions


def _session_for(user_rec: dict):
    s = requests.Session()
    auth = _login(s, user_rec["email"], user_rec["password"], user_rec.get("secret"))
    return s, auth["csrf"], auth["user"]


def _qa_product_payload(run: str, suffix: str, product_type: str = "physical") -> dict:
    sku = f"QA-IT16-{suffix}-{run}".upper()
    slug = f"qa-it16-{suffix.lower()}-{run}"
    return {
        "title": {"en": f"QA IT16 {suffix} {run}", "el": f"QA IT16 {suffix} {run}"},
        "slug": slug,
        "sku": sku,
        "barcode": "",
        "product_type": product_type,
        "brand_id": None,
        "category_ids": [],
        "description": {"en": "Draft description EN", "el": "Περιγραφή EL"},
        "body": {"en": "Draft body EN", "el": "Σώμα EL"},
        "image": "",
        "gallery": [],
        "alt": {"en": "", "el": ""},
        "specifications": [],
        "package_contents": {"en": "", "el": ""},
        "price_minor": 0,
        "cost_price_minor": None,
        "currency": "EUR",
        "tax_category_id": None,
        "price_includes_tax": False,
        "purchase_mode": "enquiry",
        "stock_tracking": False,
        "low_stock_threshold": 2,
        "weight_g": None,
        "dimensions_mm": {},
        "warranty_terms": {"en": "", "el": ""},
        "channels": ["website", "dealer", "staff"],
        "featured": False,
        "related_ids": [],
        "cross_sell_ids": [],
        "upsell_ids": [],
        "variants": [],
        "license_definition_ids": [],
        "fulfilment_mode": "manual",
        "internal_supplier_notes": "",
        "seo_title": {"en": "", "el": ""},
        "seo_description": {"en": "", "el": ""},
        "noindex": False,
        "revision": 1,
    }


def test_shop_dashboard_and_foundation_routes(superadmin_session):
    session, _, _ = superadmin_session
    dashboard = session.get(f"{API}/shop/management/dashboard", timeout=30)
    assert dashboard.status_code == 200, dashboard.text
    data = dashboard.json()
    assert data["gates"] == {
        "checkout": False,
        "financial_posting": False,
        "paid_fulfilment": False,
        "guest_checkout": False,
    }
    assert "products" in data and "orders" in data
    assert "finance" in data and isinstance(data.get("dealer_revenue"), list)
    assert "not a dealer payout" in data["definitions"]["dealer_revenue"]

    orders = session.get(f"{API}/shop/management/orders", timeout=30)
    assert orders.status_code == 200, orders.text
    assert isinstance(orders.json(), list)


def test_cms_products_endpoints_are_410(superadmin_session):
    session, csrf, _ = superadmin_session
    products = session.get(f"{API}/cms/entries/products", timeout=30)
    assert products.status_code == 410
    body = products.json()
    assert body["error"]["code"] == "SHOP_AUTHORITY_REQUIRED"

    create = session.post(
        f"{API}/cms/entries/products",
        json={"title": {"en": "x", "el": "x"}, "slug": "x", "description": {"en": "x", "el": "x"}, "body": {"en": "x", "el": "x"}, "revision": 1},
        headers=_headers(csrf),
        timeout=30,
    )
    assert create.status_code == 410
    assert create.json()["error"]["code"] == "SHOP_AUTHORITY_REQUIRED"


def test_create_publish_edit_snapshot_and_history_cost_redaction(superadmin_session, shop_state, role_sessions):
    session, csrf, _ = superadmin_session
    run = shop_state["run"]

    # Create category used for publication requirement
    category_payload = {
        "title": {"en": f"QA Cat {run}", "el": f"QA Cat {run}"},
        "slug": f"qa-cat-{run}",
        "description": {"en": "", "el": ""},
        "image": "",
        "parent_id": None,
        "order": 0,
        "status": "active",
        "seo_title": {"en": "", "el": ""},
        "seo_description": {"en": "", "el": ""},
        "product_ids": [],
        "mode": "manual",
        "rules": {},
        "member_org_ids": [],
        "revision": 1,
    }
    c_res = session.post(f"{API}/shop/taxonomy/categories", json=category_payload, headers=_headers(csrf), timeout=30)
    assert c_res.status_code == 200, c_res.text
    category = c_res.json()
    shop_state["created_category_ids"].append(category["id"])

    brands = session.get(f"{API}/shop/taxonomy/brands", timeout=30)
    assert brands.status_code == 200, brands.text
    brand_id = brands.json()[0]["id"]

    payload = _qa_product_payload(run, "MAIN", "physical")
    payload["cost_price_minor"] = 1234
    payload["internal_supplier_notes"] = "QA sensitive note"
    payload["price_minor"] = 9900
    payload["purchase_mode"] = "purchase"
    payload["image"] = "https://example.com/qa-it16-main.jpg"
    payload["alt"] = {"en": "QA image", "el": "QA εικόνα"}
    payload["brand_id"] = brand_id
    payload["category_ids"] = [category["id"]]

    created = session.post(f"{API}/shop/products", json=payload, headers=_headers(csrf), timeout=30)
    assert created.status_code == 200, created.text
    product = created.json()
    shop_state["created_product_ids"].append(product["id"])
    assert product["status"] == "draft"
    assert product["sku"].startswith("QA-IT16-")

    publish = session.post(
        f"{API}/shop/products/{product['id']}/action",
        json={"action": "publish", "revision": product["revision"], "reason": "Initial QA publication"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert publish.status_code == 200, publish.text
    published = publish.json()
    assert published["status"] == "published"
    assert published["publication"]["slug"] == payload["slug"]

    # Edit without publish should preserve previous publication snapshot
    edited_payload = dict(payload)
    edited_payload["title"] = {"en": f"QA IT16 MAIN EDIT {run}", "el": f"QA IT16 MAIN EDIT {run}"}
    edited_payload["revision"] = published["revision"]
    update = session.put(f"{API}/shop/products/{product['id']}", json=edited_payload, headers=_headers(csrf), timeout=30)
    assert update.status_code == 200, update.text
    updated = update.json()
    assert updated["status"] == "draft"
    assert updated["publication"]["title"]["en"] == payload["title"]["en"]
    assert updated["title"]["en"] != updated["publication"]["title"]["en"]

    # Cost leak risk check: admin with shop.audit.view but without shop.cost.view
    admin_s, _, _ = role_sessions["admin_audit"]
    history = admin_s.get(f"{API}/shop/products/{product['id']}/history", timeout=30)
    assert history.status_code == 200, history.text
    rows = history.json()
    assert rows and isinstance(rows, list)
    first_snapshot = rows[0]["snapshot"]
    assert "cost_price_minor" not in first_snapshot
    assert "internal_supplier_notes" not in first_snapshot
    for v in first_snapshot.get("variants", []):
        assert "cost_price_minor" not in v


def test_restricted_catalog_actor_can_create_unpriced_but_cannot_set_price_stock_cost(shop_state, role_sessions):
    cat_s, cat_csrf, _ = role_sessions["catalog_only"]
    run = shop_state["run"]

    payload = _qa_product_payload(run, "CATALOG", "digital")
    payload["price_minor"] = 0
    payload["purchase_mode"] = "enquiry"
    create = cat_s.post(f"{API}/shop/products", json=payload, headers=_headers(cat_csrf), timeout=30)
    assert create.status_code == 200, create.text
    row = create.json()
    shop_state["created_product_ids"].append(row["id"])

    # Price forge denied
    priced = dict(payload)
    priced["price_minor"] = 1000
    priced["purchase_mode"] = "purchase"
    priced["revision"] = row["revision"]
    p_res = cat_s.put(f"{API}/shop/products/{row['id']}", json=priced, headers=_headers(cat_csrf), timeout=30)
    assert p_res.status_code == 403

    # Stock flag forge denied
    latest = cat_s.get(f"{API}/shop/products/{row['id']}", timeout=30).json()
    stocky = dict(payload)
    stocky["revision"] = latest["revision"]
    stocky["product_type"] = "physical"
    stocky["stock_tracking"] = True
    stocky["low_stock_threshold"] = 3
    s_res = cat_s.put(f"{API}/shop/products/{row['id']}", json=stocky, headers=_headers(cat_csrf), timeout=30)
    assert s_res.status_code == 403

    # Cost forge denied
    latest2 = cat_s.get(f"{API}/shop/products/{row['id']}", timeout=30).json()
    costly = dict(payload)
    costly["revision"] = latest2["revision"]
    costly["cost_price_minor"] = 777
    c_res = cat_s.put(f"{API}/shop/products/{row['id']}", json=costly, headers=_headers(cat_csrf), timeout=30)
    assert c_res.status_code == 403


def test_finance_cannot_product_edit_and_marketing_cannot_mutate_shop_authority(shop_state, role_sessions):
    fin_s, fin_csrf, _ = role_sessions["finance_read"]
    cat_s, cat_csrf, _ = role_sessions["catalog_only"]

    # Finance cannot create/edit product authority
    fin_payload = _qa_product_payload(shop_state["run"], "FINDENY", "digital")
    f_create = fin_s.post(f"{API}/shop/products", json=fin_payload, headers=_headers(fin_csrf), timeout=30)
    assert f_create.status_code == 403

    # Marketing with only catalogue grants still cannot publish
    cat_payload = _qa_product_payload(shop_state["run"], "NOPUB", "digital")
    created = cat_s.post(f"{API}/shop/products", json=cat_payload, headers=_headers(cat_csrf), timeout=30)
    assert created.status_code == 200, created.text
    row = created.json()
    shop_state["created_product_ids"].append(row["id"])
    publish = cat_s.post(
        f"{API}/shop/products/{row['id']}/action",
        json={"action": "publish", "revision": row["revision"], "reason": "not allowed"},
        headers=_headers(cat_csrf),
        timeout=30,
    )
    assert publish.status_code == 403


def test_variants_uniqueness_and_duplicate_conflict(superadmin_session, shop_state):
    session, csrf, _ = superadmin_session
    run = shop_state["run"]

    payload = _qa_product_payload(run, "VARIANTA", "physical")
    payload["variants"] = [
        {
            "id": None,
            "sku": f"QA-IT16-VARA-{run}",
            "name": {"en": "Var A", "el": "Var A"},
            "attributes": {"size": "S"},
            "price_minor": 1000,
            "cost_price_minor": 200,
            "stock_tracking": False,
            "low_stock_threshold": 2,
            "status": "active",
        }
    ]
    c1 = session.post(f"{API}/shop/products", json=payload, headers=_headers(csrf), timeout=30)
    assert c1.status_code == 200, c1.text
    p1 = c1.json()
    shop_state["created_product_ids"].append(p1["id"])

    dup = _qa_product_payload(run, "VARIANTB", "physical")
    dup["variants"] = [
        {
            "id": None,
            "sku": f"QA-IT16-VARA-{run}",
            "name": {"en": "Var Dup", "el": "Var Dup"},
            "attributes": {"size": "L"},
            "price_minor": 1500,
            "cost_price_minor": 300,
            "stock_tracking": False,
            "low_stock_threshold": 2,
            "status": "active",
        }
    ]
    c2 = session.post(f"{API}/shop/products", json=dup, headers=_headers(csrf), timeout=30)
    assert c2.status_code == 409
    assert c2.json()["error"]["code"] == "DUPLICATE_SKU"


def test_csv_import_preview_validation_commit_and_replay_lock(superadmin_session, shop_state):
    session, csrf, _ = superadmin_session
    run = shop_state["run"]

    # valid create-only row
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=["id", "name_en", "name_el", "slug", "sku", "product_type", "brand_id", "category_ids", "price_minor"])
    writer.writeheader()
    writer.writerow({"id": "", "name_en": f"Import QA {run}", "name_el": f"Import QA {run}", "slug": f"qa-it16-import-{run}", "sku": f"QA-IT16-IMPORT-{run}", "product_type": "digital", "brand_id": "", "category_ids": "", "price_minor": "0"})
    files = {"file": ("qa_valid.csv", out.getvalue().encode("utf-8"), "text/csv")}
    preview = session.post(f"{API}/shop/import/products/preview", files=files, headers=_headers(csrf), timeout=30)
    assert preview.status_code == 200, preview.text
    batch = preview.json()
    assert batch["valid_count"] == 1
    assert batch["errors"] == []

    commit = session.post(f"{API}/shop/import/products/{batch['id']}/commit", headers=_headers(csrf), timeout=30)
    assert commit.status_code == 200, commit.text
    result = commit.json()["results"]
    assert len(result) == 1 and result[0]["ok"] is True
    shop_state["created_product_ids"].append(result[0]["id"])

    replay = session.post(f"{API}/shop/import/products/{batch['id']}/commit", headers=_headers(csrf), timeout=30)
    assert replay.status_code == 409

    # invalid row with existing id should be reported as row error in preview
    bad = io.StringIO()
    writer2 = csv.DictWriter(bad, fieldnames=["id", "name_en", "name_el", "slug", "sku", "product_type", "brand_id", "category_ids", "price_minor"])
    writer2.writeheader()
    writer2.writerow({"id": "not-empty", "name_en": "Bad", "name_el": "Κακό", "slug": f"qa-it16-bad-{run}", "sku": f"QA-IT16-BAD-{run}", "product_type": "digital", "brand_id": "", "category_ids": "", "price_minor": "0"})
    bad_preview = session.post(
        f"{API}/shop/import/products/preview",
        files={"file": ("qa_bad.csv", bad.getvalue().encode("utf-8"), "text/csv")},
        headers=_headers(csrf),
        timeout=30,
    )
    assert bad_preview.status_code == 200, bad_preview.text
    bp = bad_preview.json()
    assert bp["valid_count"] == 0
    assert bp["errors"] and "create new drafts only" in bp["errors"][0]["message"].lower()


def test_taxonomy_cycle_and_license_definition_no_fake_vendor_activation(superadmin_session, shop_state):
    session, csrf, _ = superadmin_session
    run = shop_state["run"]

    parent = {
        "title": {"en": f"Cycle Parent {run}", "el": f"Cycle Parent {run}"},
        "slug": f"cycle-parent-{run}",
        "description": {"en": "", "el": ""},
        "image": "",
        "parent_id": None,
        "order": 0,
        "status": "active",
        "seo_title": {"en": "", "el": ""},
        "seo_description": {"en": "", "el": ""},
        "product_ids": [],
        "mode": "manual",
        "rules": {},
        "member_org_ids": [],
        "revision": 1,
    }
    p_res = session.post(f"{API}/shop/taxonomy/categories", json=parent, headers=_headers(csrf), timeout=30)
    assert p_res.status_code == 200, p_res.text
    p_row = p_res.json()
    shop_state["created_category_ids"].append(p_row["id"])

    child = dict(parent)
    child["slug"] = f"cycle-child-{run}"
    child["title"] = {"en": f"Cycle Child {run}", "el": f"Cycle Child {run}"}
    child["parent_id"] = p_row["id"]
    c_res = session.post(f"{API}/shop/taxonomy/categories", json=child, headers=_headers(csrf), timeout=30)
    assert c_res.status_code == 200, c_res.text
    c_row = c_res.json()
    shop_state["created_category_ids"].append(c_row["id"])

    # create cycle by setting parent's parent to child
    cycle_payload = {
        "title": p_row["title"],
        "slug": p_row["slug"],
        "description": p_row.get("description", {"en": "", "el": ""}),
        "image": p_row.get("image", ""),
        "parent_id": c_row["id"],
        "order": p_row.get("order", 0),
        "status": p_row.get("status", "active"),
        "seo_title": p_row.get("seo_title", {"en": "", "el": ""}),
        "seo_description": p_row.get("seo_description", {"en": "", "el": ""}),
        "product_ids": p_row.get("product_ids", []),
        "mode": p_row.get("mode", "manual"),
        "rules": p_row.get("rules", {}),
        "member_org_ids": p_row.get("member_org_ids", []),
        "revision": p_row["revision"],
    }
    update = session.put(
        f"{API}/shop/taxonomy/categories/{p_row['id']}",
        json=cycle_payload,
        headers=_headers(csrf),
        timeout=30,
    )
    assert update.status_code == 422
    assert update.json()["error"]["code"] == "CATEGORY_CYCLE"

    lic = {
        "title": {"en": f"QA License {run}", "el": f"QA License {run}"},
        "slug": f"qa-license-{run}",
        "entitlement_kind": "support",
        "duration_days": 365,
        "requires_tool": False,
        "eligible_product_ids": [],
        "categories": ["remote"],
        "remote_eligible": True,
        "renewal_behavior": "manual",
        "activation_workflow": "vendor_api",
        "provider_adapter": "",
        "status": "active",
        "revision": 1,
    }
    l_res = session.post(f"{API}/shop/taxonomy/license-definitions", json=lic, headers=_headers(csrf), timeout=30)
    assert l_res.status_code == 409
    assert l_res.json()["error"]["code"] == "VENDOR_ADAPTER_REQUIRED"


def test_pricing_rule_activation_override_and_preview_scope(superadmin_session, shop_state, role_sessions):
    session, csrf, _ = superadmin_session
    run = shop_state["run"]

    # Create minimal product used for pricing preview/rule
    payload = _qa_product_payload(run, "PRICE", "digital")
    payload["price_minor"] = 2000
    payload["purchase_mode"] = "purchase"
    created = session.post(f"{API}/shop/products", json=payload, headers=_headers(csrf), timeout=30)
    assert created.status_code == 200, created.text
    product = created.json()
    shop_state["created_product_ids"].append(product["id"])

    # Admin (no override) cannot activate
    admin_s, admin_csrf, _ = role_sessions["admin_audit"]
    starts = datetime.now(timezone.utc).isoformat()
    ends = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    rule = {
        "name": f"QA Active Needs Override {run}",
        "scope": "quantity",
        "target_id": None,
        "product_id": product["id"],
        "category_id": None,
        "minimum_quantity": 2,
        "unit_price_minor": 1500,
        "currency": "EUR",
        "starts_at": starts,
        "ends_at": ends,
        "status": "active",
        "revision": 1,
    }
    denied = admin_s.post(f"{API}/shop/pricing/rules", json=rule, headers=_headers(admin_csrf), timeout=30)
    assert denied.status_code == 403

    # Superadmin can activate
    ok = session.post(f"{API}/shop/pricing/rules", json=rule, headers=_headers(csrf), timeout=30)
    assert ok.status_code == 200, ok.text
    row = ok.json()
    shop_state["created_rule_ids"].append(row["id"])
    assert row["status"] == "active"
    assert isinstance(row.get("approved_by"), str) and row["approved_by"]

    preview = session.post(
        f"{API}/shop/pricing/preview",
        json={"product_id": product["id"], "variant_id": None, "quantity": 2, "customer_id": None, "dealer_org_id": None},
        headers=_headers(csrf),
        timeout=30,
    )
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["unit_price_minor"] == 1500
    assert p["price_source"] == "quantity"
    assert p["checkout_enabled"] is False

    # Dealer cannot preview another dealer context
    dealer_s, dealer_csrf, _ = role_sessions["dealer_user"]
    denied_scope = dealer_s.post(
        f"{API}/shop/pricing/preview",
        json={"product_id": product["id"], "variant_id": None, "quantity": 1, "customer_id": None, "dealer_org_id": "some-other-dealer"},
        headers=_headers(dealer_csrf),
        timeout=30,
    )
    assert denied_scope.status_code == 403
    assert denied_scope.json()["error"]["code"] == "DEALER_SCOPE"


def test_storefront_toggle_changes_public_catalog_visibility_and_restores(superadmin_session):
    session, csrf, _ = superadmin_session
    settings = session.get(f"{API}/shop/management/settings", timeout=30)
    assert settings.status_code == 200, settings.text
    current = settings.json()
    original_enabled = current["storefront_enabled"]
    original_precedence = current["price_precedence"]

    toggled = session.put(
        f"{API}/shop/management/settings",
        json={
            "revision": current["revision"],
            "storefront_enabled": not original_enabled,
            "price_precedence": original_precedence,
            "reason": "QA iteration16 storefront toggle check",
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert toggled.status_code == 200, toggled.text

    public_list = session.get(f"{API}/public/content/products", timeout=30)
    assert public_list.status_code == 200, public_list.text
    if original_enabled:
        assert public_list.json() == []
        detail = session.get(f"{API}/public/content/products/topdon-phoenix-smart", timeout=30)
        assert detail.status_code == 404

    latest = session.get(f"{API}/shop/management/settings", timeout=30).json()
    restore = session.put(
        f"{API}/shop/management/settings",
        json={
            "revision": latest["revision"],
            "storefront_enabled": original_enabled,
            "price_precedence": original_precedence,
            "reason": "QA iteration16 restore storefront",
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert restore.status_code == 200, restore.text


def test_shop_presentation_save_publish_and_restore_original(superadmin_session):
    session, csrf, _ = superadmin_session
    current = session.get(f"{API}/cms/shop-presentation", timeout=30)
    assert current.status_code == 200, current.text
    original = current.json()
    original_publication = original.get("publication") or {}

    marker = f"QA Iteration16 intro {uuid.uuid4().hex[:6]}"
    draft = dict(original["draft"])
    intro = dict(draft.get("intro", {"en": "", "el": ""}))
    intro["en"] = marker
    intro["el"] = marker
    draft["intro"] = intro
    draft["revision"] = original["revision"]

    saved = session.put(f"{API}/cms/shop-presentation", json=draft, headers=_headers(csrf), timeout=30)
    assert saved.status_code == 200, saved.text
    after_save = saved.json()
    assert after_save["draft"]["intro"]["en"] == marker

    published = session.post(
        f"{API}/cms/shop-presentation/publish",
        json={"revision": after_save["revision"], "reason": "QA iteration16 publish check"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert published.status_code == 200, published.text

    public_now = session.get(f"{API}/public/shop-presentation", timeout=30)
    assert public_now.status_code == 200, public_now.text
    assert public_now.json().get("intro", {}).get("en") == marker

    history = session.get(f"{API}/cms/shop-presentation/history", timeout=30)
    assert history.status_code == 200, history.text
    rows = history.json()
    assert rows, "Expected presentation history records"
    restore_row = next((r for r in rows if r.get("snapshot", {}).get("draft", {}).get("intro", {}).get("en") != marker), None)
    assert restore_row is not None, "Expected prior presentation snapshot for restore"
    restore_id = restore_row["id"]

    current2 = session.get(f"{API}/cms/shop-presentation", timeout=30).json()
    restored = session.post(
        f"{API}/cms/shop-presentation/restore",
        json={"revision": current2["revision"], "history_id": restore_id},
        headers=_headers(csrf),
        timeout=30,
    )
    assert restored.status_code == 200, restored.text

    current3 = session.get(f"{API}/cms/shop-presentation", timeout=30).json()
    republish = session.post(
        f"{API}/cms/shop-presentation/publish",
        json={"revision": current3["revision"], "reason": "QA iteration16 restore publish"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert republish.status_code == 200, republish.text

    public_final = session.get(f"{API}/public/shop-presentation", timeout=30)
    assert public_final.status_code == 200, public_final.text
    final_intro_en = public_final.json().get("intro", {}).get("en", "")
    assert final_intro_en != marker
    if original_publication:
        assert final_intro_en == original_publication.get("intro", {}).get("en", final_intro_en)
