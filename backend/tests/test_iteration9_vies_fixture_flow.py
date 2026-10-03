"""Iteration9 targeted VIES fixture flow: auth+mfa, lookup, create customer, persistence checks."""

import json
from pathlib import Path

import pyotp
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient


STATE_PATH = Path("/tmp/iteration9_ui_state.json")


@pytest.mark.order(1)
def test_iteration9_vies_seeded_flow():
    if not STATE_PATH.exists():
        pytest.skip("iteration9 state file missing")

    state = json.loads(STATE_PATH.read_text())
    env = dotenv_values("/app/frontend/.env")
    base_url = (env.get("REACT_APP_BACKEND_URL") or "").rstrip("/")
    if not base_url:
        pytest.skip("REACT_APP_BACKEND_URL missing")

    api = f"{base_url}/api/v1"
    origin_headers = {"Origin": base_url, "Content-Type": "application/json"}

    session = requests.Session()

    login = session.post(
        f"{api}/auth/login",
        json={"email": state["qa_email"], "password": state["qa_password"]},
        headers=origin_headers,
        timeout=20,
    )
    assert login.status_code == 200
    login_data = login.json()
    assert login_data.get("mfa_required") is True
    assert isinstance(login_data.get("challenge"), str) and login_data["challenge"]

    mfa = session.post(
        f"{api}/auth/mfa",
        json={"challenge": login_data["challenge"], "code": pyotp.TOTP(state["qa_totp_secret"]).now()},
        headers=origin_headers,
        timeout=20,
    )
    assert mfa.status_code == 200
    mfa_data = mfa.json()
    csrf = mfa_data.get("csrf")
    assert isinstance(csrf, str) and csrf

    auth_headers = {**origin_headers, "X-CSRF-Token": csrf}

    lookup = session.post(
        f"{api}/crm/vies/lookup",
        json={"country_code": "CY", "vat_number": state["national_vat"]},
        headers=auth_headers,
        timeout=20,
    )
    assert lookup.status_code == 200
    lookup_data = lookup.json()
    assert lookup_data.get("state") == "valid"
    assert lookup_data.get("cached") is True
    assert lookup_data.get("id") == state["lookup_id"]

    payload = {
        "business_name": lookup_data.get("business_name") or f"QA VIES fixture business {state['run']}",
        "legal_name": lookup_data.get("business_name") or f"QA VIES fixture business {state['run']}",
        "name": state["qa_contact_name"],
        "email": state["qa_contact_email"],
        "phone": "",
        "country_code": "CY",
        "city": lookup_data.get("city") or "Nicosia",
        "address": lookup_data.get("address") or "QA fixture address",
        "postal_code": lookup_data.get("postal_code") or "1000",
        "vat_number": lookup_data.get("full_vat_number"),
        "customer_type": "business",
        "status": "active",
        "reason": "",
        "creation_method": "vies",
        "vies_lookup_id": lookup_data.get("id"),
        "vies_fallback_acknowledged": False,
    }
    create = session.post(
        f"{api}/customers",
        json=payload,
        headers={**auth_headers, "Idempotency-Key": f"it9-{state['run']}"},
        timeout=25,
    )
    assert create.status_code == 200
    created = create.json()
    assert created["source"] == "vies"
    assert created["marketing_consent"] is False
    assert created["vat_validation"]["state"] == "valid"
    assert created["vat_validation"]["lookup_id"] == state["lookup_id"]

    state["created_customer_id"] = created["id"]
    STATE_PATH.write_text(json.dumps(state))

    listing = session.get(
        f"{api}/customers?search={state['qa_contact_email']}",
        headers=auth_headers,
        timeout=20,
    )
    assert listing.status_code == 200
    rows = listing.json()
    assert any(r.get("id") == created["id"] for r in rows)

    db_env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(db_env["MONGO_URL"])
    db = mongo[db_env["DB_NAME"]]
    db_row = db.customers.find_one({"id": created["id"]}, {"_id": 0})
    wallet = db.wallets.find_one({"customer_id": created["id"]}, {"_id": 0})
    mongo.close()

    assert db_row is not None
    assert db_row.get("source") == "vies"
    assert db_row.get("vat_validation", {}).get("state") == "valid"
    assert db_row.get("vat_validation", {}).get("lookup_id") == state["lookup_id"]
    assert db_row.get("marketing_consent") is False
    assert db_row.get("tax_exemption") in (None, False)
    assert wallet is not None
    assert wallet.get("available") == 0
    assert wallet.get("reserved") == 0
