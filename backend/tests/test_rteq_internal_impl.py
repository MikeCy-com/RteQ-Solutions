"""Core API integration tests for RTEQ OS first internal implementation."""

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient


def _read_env_file(path: str) -> dict:
    data = {}
    for line in open(path, "r", encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


FRONTEND_ENV = _read_env_file("/app/frontend/.env")
BASE_URL = FRONTEND_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"

BACKEND_ENV = dotenv_values("/app/backend/.env")
BOOTSTRAP_TOKEN = BACKEND_ENV.get("BOOTSTRAP_TOKEN", "")
OWNER_EMAIL = (BACKEND_ENV.get("OWNER_EMAIL", "") or "").lower()
APP_ORIGIN = BACKEND_ENV.get("APP_ORIGIN", "")
APP_ORIGIN = APP_ORIGIN.rstrip("/")
MONGO_URL = BACKEND_ENV.get("MONGO_URL", "")
DB_NAME = BACKEND_ENV.get("DB_NAME", "")


@pytest.fixture(scope="session")
def state():
    # Tracks all test-created entities for cleanup and cross-test reuse.
    return {
        "owner_password": f"QaOwner!{uuid.uuid4().hex[:20]}",
        "owner_user_id": None,
        "owner_created": False,
        "owner_challenge": None,
        "owner_secret": None,
        "owner_csrf": "",
        "customer_a": None,
        "customer_b": None,
        "customer_a_login": None,
        "customer_b_login": None,
        "customer_a_password": f"QaCustA!{uuid.uuid4().hex[:20]}",
        "customer_b_password": f"QaCustB!{uuid.uuid4().hex[:20]}",
        "qa_page_id": None,
        "qa_product_id": None,
        "qa_service_id": None,
        "qa_order_id": None,
        "qa_file_id": None,
        "qa_funding_id": None,
        "qa_ticket_id": None,
        "qa_knowledge_id": None,
        "qa_campaign_id": None,
        "qa_customer_formula_id": None,
        "original_config": None,
    }


@pytest.fixture(scope="session")
def owner_session(state):
    # Owner setup/login + MFA flow and cookie/csrf session state.
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})

    setup_status = s.get(f"{API}/auth/setup-status", timeout=30)
    assert setup_status.status_code == 200
    setup_required = setup_status.json()["setup_required"]

    if setup_required:
        setup_payload = {
            "token": BOOTSTRAP_TOKEN,
            "name": "QA Owner Validation",
            "password": state["owner_password"],
        }
        setup_resp = s.post(f"{API}/auth/setup", json=setup_payload, timeout=30)
        assert setup_resp.status_code == 200
        data = setup_resp.json()
        state["owner_created"] = True
        state["owner_challenge"] = data["challenge"]
        state["owner_secret"] = data["secret"]

        code = pyotp.TOTP(state["owner_secret"]).now()
        mfa_resp = s.post(f"{API}/auth/mfa", json={"challenge": data["challenge"], "code": code}, timeout=30)
        assert mfa_resp.status_code == 200
        mfa_data = mfa_resp.json()
        state["owner_csrf"] = mfa_data["csrf"]
    else:
        pytest.skip("Owner setup already completed in environment; setup-only flow skipped.")

    me_resp = s.get(f"{API}/auth/me", timeout=30)
    assert me_resp.status_code == 200
    me = me_resp.json()["user"]
    state["owner_user_id"] = me["id"]
    assert me["email"] == OWNER_EMAIL
    return s


@pytest.fixture(scope="session")
def customer_a_session(state):
    # Session for QA Customer A.
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="session")
def customer_b_session(state):
    # Session for QA Customer B.
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


def _mut_headers(csrf: str) -> dict:
    return {"X-CSRF-Token": csrf, "Origin": APP_ORIGIN, "Content-Type": "application/json"}


def test_health_and_public_routes():
    # Health and key public endpoints.
    health = requests.get(f"{BASE_URL}/api/health", timeout=30)
    assert health.status_code == 200
    assert health.json().get("status") == "ok"

    for path in ["/", "/services", "/company", "/shop", "/contact"]:
        page = requests.get(f"{BASE_URL}{path}", timeout=30)
        assert page.status_code == 200

    config = requests.get(f"{API}/public/config", timeout=30)
    assert config.status_code == 200
    cfg = config.json()
    assert "brand" in cfg and "public_nav" in cfg


def test_owner_auth_setup_mfa_and_csrf(owner_session, state):
    # Owner setup->MFA and CSRF/origin enforcement on mutation.
    assert state["owner_created"] is True

    bad = owner_session.put(
        f"{API}/cms/config",
        json={"id": "site"},
        headers={"X-CSRF-Token": state["owner_csrf"], "Content-Type": "application/json"},
        timeout=30,
    )
    assert bad.status_code in (403, 422)


def test_register_two_customers_and_reserved_email_rejected(state, customer_a_session, customer_b_session):
    # Customer registration and validation protections.
    uniq = uuid.uuid4().hex[:8]
    email_a = f"qa.customer.a.{uniq}@example.com"
    email_b = f"qa.customer.b.{uniq}@example.com"

    bad_extra = customer_a_session.post(
        f"{API}/auth/register",
        json={
            "name": "QA Customer A",
            "email": email_a,
            "password": state["customer_a_password"],
            "business_name": "QA Business A",
            "language": "en",
            "unexpected": "forbidden",
        },
        timeout=30,
    )
    assert bad_extra.status_code == 422

    reserved = customer_a_session.post(
        f"{API}/auth/register",
        json={
            "name": "Reserved Owner",
            "email": OWNER_EMAIL,
            "password": f"OwnerReserved!{uniq}XYZ",
            "business_name": "Reserved Owner Biz",
            "language": "en",
        },
        timeout=30,
    )
    assert reserved.status_code == 409

    reg_a = customer_a_session.post(
        f"{API}/auth/register",
        json={
            "name": "QA Customer A",
            "email": email_a,
            "password": state["customer_a_password"],
            "business_name": "QA Business A",
            "language": "en",
        },
        timeout=30,
    )
    assert reg_a.status_code == 200
    a_user = reg_a.json()["user"]

    reg_b = customer_b_session.post(
        f"{API}/auth/register",
        json={
            "name": "QA Customer B",
            "email": email_b,
            "password": state["customer_b_password"],
            "business_name": "QA Business B",
            "language": "el",
        },
        timeout=30,
    )
    assert reg_b.status_code == 200
    b_user = reg_b.json()["user"]

    state["customer_a"] = {"email": email_a, "user_id": a_user["id"], "customer_id": a_user["customer_ids"][0], "csrf": reg_a.json()["csrf"]}
    state["customer_b"] = {"email": email_b, "user_id": b_user["id"], "customer_id": b_user["customer_ids"][0], "csrf": reg_b.json()["csrf"]}

    # Persist default mutation headers for subsequent authenticated customer calls.
    customer_a_session.headers.update({"X-CSRF-Token": state["customer_a"]["csrf"], "Origin": APP_ORIGIN})
    customer_b_session.headers.update({"X-CSRF-Token": state["customer_b"]["csrf"], "Origin": APP_ORIGIN})


def test_customer_data_isolation_and_forbidden_admin(state, customer_a_session):
    # Cross-customer isolation and protected endpoint controls.
    assert state["customer_a"] and state["customer_b"]

    cid_b = state["customer_b"]["customer_id"]
    detail_b = customer_a_session.get(f"{API}/customers/{cid_b}", timeout=30)
    assert detail_b.status_code == 404

    wallet_b = customer_a_session.get(f"{API}/wallet/{cid_b}", timeout=30)
    assert wallet_b.status_code in (403, 404)

    admin_users = customer_a_session.get(f"{API}/admin/users", timeout=30)
    assert admin_users.status_code == 403


def test_cms_update_and_restore(owner_session, state):
    # CMS config persistence and restoration.
    conf = owner_session.get(f"{API}/public/config", timeout=30)
    assert conf.status_code == 200
    cfg = conf.json()
    state["original_config"] = cfg

    updated = {
        "version": cfg["version"],
        "brand": {**cfg["brand"], "accent": "#F97316"},
        "content": cfg["content"],
        "labels": cfg["labels"],
        "public_nav": cfg["public_nav"],
        "admin_nav": cfg["admin_nav"],
        "portal_nav": cfg["portal_nav"],
        "categories": cfg["categories"],
        "public_services": cfg["public_services"],
    }

    save = owner_session.put(f"{API}/cms/config", json=updated, headers=_mut_headers(state["owner_csrf"]), timeout=30)
    assert save.status_code == 200

    latest = owner_session.get(f"{API}/public/config", timeout=30)
    assert latest.status_code == 200
    assert latest.json()["brand"]["accent"] == "#F97316"


def test_cms_page_publish_and_product_publish(owner_session, state):
    # CMS page/product bilingual publish requirements and visibility.
    slug = f"qa-page-{uuid.uuid4().hex[:8]}"
    invalid_page = owner_session.post(
        f"{API}/cms/pages",
        json={
            "title": {"en": "QA Title EN", "el": ""},
            "slug": slug,
            "body": {"en": "QA Body EN", "el": ""},
            "status": "published",
            "image": "",
            "seo_title": {"en": "SEO EN", "el": ""},
            "seo_description": {"en": "DESC EN", "el": ""},
        },
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert invalid_page.status_code == 422

    page = owner_session.post(
        f"{API}/cms/pages",
        json={
            "title": {"en": "QA EN", "el": "QA EL"},
            "slug": slug,
            "body": {"en": "Body EN", "el": "Body EL"},
            "status": "published",
            "image": "",
            "seo_title": {"en": "SEO EN", "el": "SEO EL"},
            "seo_description": {"en": "DESC EN", "el": "DESC EL"},
        },
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert page.status_code == 200
    state["qa_page_id"] = page.json()["id"]

    pub_page = requests.get(f"{API}/public/pages/{slug}", timeout=30)
    assert pub_page.status_code == 200

    sku = f"QA-SKU-{uuid.uuid4().hex[:6]}"
    product = owner_session.post(
        f"{API}/cms/products",
        json={
            "name": {"en": "QA Product EN", "el": "QA Product EL"},
            "description": {"en": "QA Description EN", "el": "QA Description EL"},
            "sku": sku,
            "brand": "RTEQ",
            "price_minor": 12345,
            "image": "",
            "status": "published",
        },
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert product.status_code == 200
    state["qa_product_id"] = product.json()["id"]

    public_products = requests.get(f"{API}/public/products", timeout=30)
    assert public_products.status_code == 200
    assert any(p["id"] == state["qa_product_id"] for p in public_products.json())


def test_crm_entitlement_gate_and_sales_ticket(state, owner_session, customer_a_session):
    # CRM entitlement creation and support gating behavior.
    cid = state["customer_a"]["customer_id"]

    technical = customer_a_session.post(
        f"{API}/support/tickets",
        json={"subject": "QA technical", "description": "Need technical support", "category": "technical", "priority": "normal"},
        timeout=30,
    )
    assert technical.status_code == 409

    sales = customer_a_session.post(
        f"{API}/support/tickets",
        json={"subject": "QA sales", "description": "Need product information", "category": "sales", "priority": "normal"},
        timeout=30,
    )
    assert sales.status_code == 200
    state["qa_ticket_id"] = sales.json()["id"]

    starts = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    ends = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    ent = owner_session.post(
        f"{API}/customers/{cid}/records/entitlements",
        json={"name": "QA Support Entitlement", "starts_at": starts, "ends_at": ends, "status": "active", "tier": "standard"},
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert ent.status_code == 200

    technical_after = customer_a_session.post(
        f"{API}/support/tickets",
        json={"subject": "QA technical 2", "description": "Need technical support now", "category": "technical", "priority": "high"},
        timeout=30,
    )
    assert technical_after.status_code == 200


def test_file_service_order_upload_quarantine_and_download_denied(state, owner_session, customer_a_session):
    # File service catalog + draft order + real upload quarantine behavior.
    service = owner_session.post(
        f"{API}/file-services",
        json={
            "name": {"en": "QA File Service EN", "el": "QA File Service EL"},
            "description": {"en": "QA Description EN", "el": "QA Description EL"},
            "token_price": 10,
            "category": "ecu",
            "status": "active",
            "requires_file": True,
            "fields": [{"key": "note", "label": "Note", "type": "text", "required": True, "options": []}],
        },
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert service.status_code == 200
    state["qa_service_id"] = service.json()["id"]

    order = customer_a_session.post(
        f"{API}/file-orders",
        json={
            "service_ids": [state["qa_service_id"]],
            "vehicle": "QA Vehicle",
            "ecu": "QA ECU",
            "notes": "QA draft order",
            "answers": {f"{state['qa_service_id']}:note": "hello"},
        },
        timeout=30,
    )
    assert order.status_code == 200
    state["qa_order_id"] = order.json()["id"]

    files = {"file": ("qa.bin", b"RTEQ-TEST-BINARY", "application/octet-stream")}
    form = {"role": "input"}
    upload = customer_a_session.post(
        f"{API}/file-orders/{state['qa_order_id']}/upload",
        files=files,
        data=form,
        headers={"X-CSRF-Token": state["customer_a"]["csrf"], "Origin": APP_ORIGIN, "Content-Type": None},
        timeout=60,
    )
    assert upload.status_code == 200
    state["qa_file_id"] = upload.json()["id"]
    assert upload.json()["status"] == "quarantined"

    denied = customer_a_session.get(f"{API}/files/{state['qa_file_id']}/download", timeout=30)
    assert denied.status_code == 403


def test_wallet_pending_and_self_approval_forbidden_no_balance_change(state, owner_session, customer_a_session):
    # Funding pending flow and self-approval block with no posted credit.
    cid = state["customer_a"]["customer_id"]
    wallet_before = customer_a_session.get(f"{API}/wallet/{cid}", timeout=30)
    assert wallet_before.status_code == 200
    available_before = wallet_before.json()["available"]

    funding = customer_a_session.post(
        f"{API}/funding",
        json={"amount_tokens": 50, "method": "bank", "reference": "QA-REF-001"},
        headers={**_mut_headers(state["customer_a"]["csrf"])},
        timeout=30,
    )
    assert funding.status_code == 200
    state["qa_funding_id"] = funding.json()["id"]
    assert funding.json()["status"] == "pending"

    approve_self = customer_a_session.post(
        f"{API}/finance/funding/{state['qa_funding_id']}/approve",
        json={"reference": "RECEIPT-QA-001"},
        headers={**_mut_headers(state["customer_a"]["csrf"])},
        timeout=30,
    )
    assert approve_self.status_code == 403

    wallet_after = customer_a_session.get(f"{API}/wallet/{cid}", timeout=30)
    assert wallet_after.status_code == 200
    assert wallet_after.json()["available"] == available_before

    owner_funding_list = owner_session.get(f"{API}/finance/funding", timeout=30)
    assert owner_funding_list.status_code == 200
    assert any(x["id"] == state["qa_funding_id"] and x["status"] == "pending" for x in owner_funding_list.json())


def test_marketing_knowledge_reports_and_capabilities(state, owner_session, customer_a_session):
    # Marketing drafts/consent, knowledge visibility, reports/csv, capabilities.
    cid = state["customer_a"]["customer_id"]

    consent_on = customer_a_session.post(
        f"{API}/customers/{cid}/consent",
        json={"allowed": True},
        headers={**_mut_headers(state["customer_a"]["csrf"])},
        timeout=30,
    )
    assert consent_on.status_code == 200

    marketing = owner_session.get(f"{API}/marketing", timeout=30)
    assert marketing.status_code == 200
    assert "eligible" in marketing.json()

    campaign = owner_session.post(
        f"{API}/marketing/campaigns",
        json={"title": "QA Campaign", "body": "QA draft", "language": "en", "status": "draft"},
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert campaign.status_code == 200
    state["qa_campaign_id"] = campaign.json()["id"]

    article = owner_session.post(
        f"{API}/knowledge",
        json={"title": "QA Published Knowledge", "body": "QA body", "language": "en", "status": "published"},
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert article.status_code == 200
    state["qa_knowledge_id"] = article.json()["id"]

    customer_knowledge = customer_a_session.get(f"{API}/knowledge", timeout=30)
    assert customer_knowledge.status_code == 200
    assert any(k["id"] == state["qa_knowledge_id"] and k["status"] == "published" for k in customer_knowledge.json())

    formula_business = f"=QA Formula Biz {uuid.uuid4().hex[:6]}"
    formula_customer = owner_session.post(
        f"{API}/customers",
        json={
            "business_name": formula_business,
            "name": "QA Formula Name",
            "email": f"qa.formula.{uuid.uuid4().hex[:8]}@example.com",
            "phone": "",
            "country_code": "CY",
            "city": "Limassol",
            "vat_number": "",
            "customer_type": "business",
            "status": "active",
            "reason": "",
        },
        headers=_mut_headers(state["owner_csrf"]),
        timeout=30,
    )
    assert formula_customer.status_code == 200
    state["qa_customer_formula_id"] = formula_customer.json()["id"]

    csv_export = owner_session.get(f"{API}/reports/customers.csv", timeout=30)
    assert csv_export.status_code == 200
    assert "'" + formula_business in csv_export.text

    reports = owner_session.get(f"{API}/reports", timeout=30)
    assert reports.status_code == 200
    assert "customers" in reports.json()

    created_date = formula_customer.json()["created_at"][:10]
    report_params = {"from": created_date, "to": created_date, "customer_id": formula_customer.json()["id"]}
    filtered_reports = owner_session.get(f"{API}/reports", params=report_params, timeout=30)
    assert filtered_reports.status_code == 200
    assert filtered_reports.json()["customers"] == 1
    assert filtered_reports.json()["filters"] == {"from": created_date, "to": created_date, "customer_id": formula_customer.json()["id"]}

    customer_options = owner_session.get(f"{API}/reports/customer-options", params={"q": formula_business[1:]}, timeout=30)
    assert customer_options.status_code == 200
    assert customer_options.json()["items"] == [{"id": formula_customer.json()["id"], "name": formula_business}]
    assert "email" not in customer_options.json()["items"][0]

    filtered_csv = owner_session.get(f"{API}/reports/customers.csv", params=report_params, timeout=30)
    assert filtered_csv.status_code == 200
    assert "'" + formula_business in filtered_csv.text
    assert state["customer_a"]["email"] not in filtered_csv.text

    queued_export = owner_session.post(
        f"{API}/reports/exports",
        json={"from_date": created_date, "to_date": created_date, "customer_id": formula_customer.json()["id"]},
        headers=_mut_headers(state["owner_csrf"]), timeout=30,
    )
    assert queued_export.status_code == 200
    export_job = queued_export.json()
    state["qa_report_export_id"] = export_job["id"]
    assert export_job["status"] in {"queued", "processing", "ready"}
    assert "csv_content" not in export_job
    assert "customer_id" not in export_job["filters"]
    assert export_job["expires_at"]
    export_list = owner_session.get(f"{API}/reports/exports", timeout=30)
    assert export_list.status_code == 200
    assert any(row["id"] == export_job["id"] for row in export_list.json())
    assert all("csv_content" not in row and "customer_ids" not in row for row in export_list.json())

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and export_job["status"] in {"queued", "processing"}:
        time.sleep(0.25)
        status_response = owner_session.get(f"{API}/reports/exports/{export_job['id']}", timeout=30)
        assert status_response.status_code == 200
        export_job = status_response.json()
    assert export_job["status"] == "ready"
    assert export_job["row_count"] == 1
    assert "csv_content" not in export_job and "customer_ids" not in export_job

    async_csv = owner_session.get(f"{API}/reports/exports/{export_job['id']}/download", timeout=30)
    assert async_csv.status_code == 200
    assert "'" + formula_business in async_csv.text
    assert async_csv.headers.get("Cache-Control") == "no-store"
    assert customer_a_session.get(f"{API}/reports/exports/{export_job['id']}", timeout=30).status_code == 403

    invalid_range = owner_session.get(f"{API}/reports", params={"from": "2026-10-31", "to": "2026-10-01"}, timeout=30)
    assert invalid_range.status_code == 422

    caps = owner_session.get(f"{API}/capabilities", timeout=30)
    assert caps.status_code == 200
    data = caps.json()
    assert data["private_storage"] is True and data["ai"] is False


def test_restore_cms_config(owner_session, state):
    # Restore original CMS config to avoid persistent QA content drift.
    original = state.get("original_config")
    assert original is not None

    current = owner_session.get(f"{API}/public/config", timeout=30)
    assert current.status_code == 200

    payload = {
        "version": current.json()["version"],
        "brand": original["brand"],
        "content": original["content"],
        "labels": original["labels"],
        "public_nav": original["public_nav"],
        "admin_nav": original["admin_nav"],
        "portal_nav": original["portal_nav"],
        "categories": original["categories"],
        "public_services": original["public_services"],
    }
    restored = owner_session.put(f"{API}/cms/config", json=payload, headers=_mut_headers(state["owner_csrf"]), timeout=30)
    assert restored.status_code == 200


def test_cleanup_created_data_and_owner(state):
    # Direct DB cleanup for temporary owner and QA entities.
    if not MONGO_URL or not DB_NAME:
        pytest.skip("Mongo env unavailable for cleanup verification.")

    mongo = MongoClient(MONGO_URL)
    db = mongo[DB_NAME]

    if state.get("qa_report_export_id"):
        db.report_exports.delete_many({"id": state["qa_report_export_id"]})
    if state.get("qa_order_id"):
        db.file_assets.delete_many({"order_id": state["qa_order_id"]})
        db.file_orders.delete_many({"id": state["qa_order_id"]})
    if state.get("qa_service_id"):
        db.file_services.delete_many({"id": state["qa_service_id"]})
    if state.get("qa_funding_id"):
        db.funding_requests.delete_many({"id": state["qa_funding_id"]})
        db.wallet_entries.delete_many({"reference_id": state["qa_funding_id"]})
    if state.get("qa_ticket_id"):
        db.ticket_messages.delete_many({"ticket_id": state["qa_ticket_id"]})
        db.tickets.delete_many({"id": state["qa_ticket_id"]})
    if state.get("qa_knowledge_id"):
        db.knowledge_articles.delete_many({"id": state["qa_knowledge_id"]})
    if state.get("qa_campaign_id"):
        db.campaigns.delete_one({"id": state["qa_campaign_id"]})
    if state.get("qa_page_id"):
        page = db.cms_pages.find_one({"id": state["qa_page_id"]})
        if page and page.get("slug"):
            db.redirects.delete_many({"old_path": f"/pages/{page['slug']}"})
        db.cms_pages.delete_many({"id": state["qa_page_id"]})
    if state.get("qa_product_id"):
        db.products.delete_many({"id": state["qa_product_id"]})

    for customer_key in ("customer_a", "customer_b"):
        c = state.get(customer_key)
        if not c:
            continue
        cid = c["customer_id"]
        uid = c["user_id"]
        db.entitlements.delete_many({"customer_id": cid})
        db.vehicles.delete_many({"customer_id": cid})
        db.devices.delete_many({"customer_id": cid})
        db.customer_contacts.delete_many({"customer_id": cid})
        db.conversations.delete_many({"customer_id": cid})
        db.communications.delete_many({"customer_id": cid})
        db.wallet_entries.delete_many({"customer_id": cid})
        db.funding_requests.delete_many({"customer_id": cid})
        db.file_assets.delete_many({"customer_id": cid})
        db.file_orders.delete_many({"customer_id": cid})
        db.ticket_messages.delete_many({"customer_id": cid})
        db.tickets.delete_many({"customer_id": cid})
        db.wallets.delete_many({"customer_id": cid})
        db.customer_consents.delete_many({"customer_id": cid})
        db.customers.delete_many({"id": cid})
        db.users.delete_many({"id": uid})
        db.sessions.delete_many({"user_id": uid})
        db.auth_challenges.delete_many({"user_id": uid})

    if state.get("qa_customer_formula_id"):
        fid = state["qa_customer_formula_id"]
        db.wallets.delete_many({"customer_id": fid})
        db.customers.delete_many({"id": fid})

    if state.get("owner_created") and state.get("owner_user_id"):
        owner_id = state["owner_user_id"]
        db.sessions.delete_many({"user_id": owner_id})
        db.auth_challenges.delete_many({"user_id": owner_id})
        db.mfa_replays.delete_many({"key": {"$regex": owner_id}})
        db.users.delete_many({"id": owner_id, "name": "QA Owner Validation", "bootstrap_owner": True})

    still_owner = db.users.find_one({"name": "QA Owner Validation", "email": OWNER_EMAIL})
    assert still_owner is None
