"""Targeted seed/verify/cleanup helper for iteration9 VIES valid UI flow."""

from __future__ import annotations

import json
import os
import stat
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient


STATE_PATH = "/tmp/iteration9_ui_state.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_db():
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]
    return env, mongo, db


def seed() -> None:
    env, mongo, db = _load_db()
    run = uuid.uuid4().hex[:10]
    qa_actor_id = f"qa-it9-super-admin-{run}"
    qa_email = f"qa.vies.final.admin.{run}@example.com"
    qa_password = f"Qa!IT9{run}StrongPass123"
    qa_secret = pyotp.random_base32()

    national_vat = f"QA{run}".upper()
    full_vat = f"CY{national_vat}"
    lookup_id = str(uuid.uuid4())
    now_iso = _utc_now()
    expiry_iso = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())

    db.users.insert_one(
        {
            "id": qa_actor_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA IT9 Super Admin {run}",
            "email": qa_email,
            "password_hash": hasher.hash(qa_password),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(qa_secret.encode()).decode(),
            "security_version": 0,
            "email_verified": False,
        }
    )

    db.vies_checks.insert_one(
        {
            "id": lookup_id,
            "actor_id": qa_actor_id,
            "country_code": "CY",
            "crm_country_code": "CY",
            "vat_number": national_vat,
            "full_vat_number": full_vat,
            "state": "valid",
            "environment": "production",
            "provider": "EC_VIES",
            "checked_at": now_iso,
            "created_at": now_iso,
            "updated_at": now_iso,
            "expires_at": expiry_iso,
            "business_name": f"QA VIES fixture business {run}",
            "address": "QA fixture address",
            "city": "Nicosia",
            "postal_code": "1000",
            "request_identifier": f"QA-FIXTURE-{run}",
            "provider_request_date": now_iso,
            "error_code": None,
            "fixture_only": True,
        }
    )

    state = {
        "run": run,
        "qa_actor_id": qa_actor_id,
        "qa_email": qa_email,
        "qa_password": qa_password,
        "qa_totp_secret": qa_secret,
        "lookup_id": lookup_id,
        "country_code": "CY",
        "national_vat": national_vat,
        "full_vat": full_vat,
        "qa_contact_name": f"QA VIES Final Contact {run}",
        "qa_contact_email": f"qa.vies.final.{run}@example.com",
        "created_customer_id": None,
    }

    with open(STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.chmod(STATE_PATH, stat.S_IRUSR | stat.S_IWUSR)

    mongo.close()
    print(STATE_PATH)


def mark_customer(customer_id: str) -> None:
    if not os.path.exists(STATE_PATH):
        raise SystemExit("missing_state")
    with open(STATE_PATH, "r", encoding="utf-8") as handle:
        state = json.load(handle)
    state["created_customer_id"] = customer_id
    with open(STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.chmod(STATE_PATH, stat.S_IRUSR | stat.S_IWUSR)
    print("ok")


def verify_customer() -> None:
    if not os.path.exists(STATE_PATH):
        raise SystemExit("missing_state")
    with open(STATE_PATH, "r", encoding="utf-8") as handle:
        state = json.load(handle)

    _, mongo, db = _load_db()
    row = db.customers.find_one({"email": state["qa_contact_email"]}, {"_id": 0})
    wallet = db.wallets.find_one({"customer_id": row["id"]}, {"_id": 0}) if row else None

    output = {
        "customer": row,
        "wallet": wallet,
        "expected_lookup_id": state["lookup_id"],
        "qa_actor_id": state["qa_actor_id"],
    }
    print(json.dumps(output))
    mongo.close()


def cleanup() -> None:
    if not os.path.exists(STATE_PATH):
        return
    with open(STATE_PATH, "r", encoding="utf-8") as handle:
        state = json.load(handle)

    env, mongo, db = _load_db()

    qa_actor_id = state.get("qa_actor_id")
    qa_email = state.get("qa_email")
    lookup_id = state.get("lookup_id")
    qa_contact_email = state.get("qa_contact_email")
    created_customer_id = state.get("created_customer_id")

    if created_customer_id:
        db.wallets.delete_many({"customer_id": created_customer_id, "available": 0, "reserved": 0})
        db.customers.delete_many({"id": created_customer_id, "email": qa_contact_email})
    else:
        # exact email fallback for this run only
        row = db.customers.find_one({"email": qa_contact_email}, {"_id": 0, "id": 1})
        if row:
            db.wallets.delete_many({"customer_id": row["id"], "available": 0, "reserved": 0})
            db.customers.delete_many({"id": row["id"], "email": qa_contact_email})

    if lookup_id and qa_actor_id:
        db.vies_checks.delete_many({"id": lookup_id, "actor_id": qa_actor_id, "fixture_only": True})

    if qa_actor_id:
        db.sessions.delete_many({"user_id": qa_actor_id})
        db.auth_challenges.delete_many({"user_id": qa_actor_id})
        db.users.delete_many({"id": qa_actor_id, "email": qa_email})

    owner_email = (env.get("OWNER_EMAIL") or "").lower()
    owner_exists = bool(db.users.find_one({"email": owner_email}, {"_id": 0, "id": 1}))
    qa_left = {
        "users": db.users.count_documents({"id": qa_actor_id}),
        "vies_checks": db.vies_checks.count_documents({"id": lookup_id}),
        "customers": db.customers.count_documents({"email": qa_contact_email}),
        "sessions": db.sessions.count_documents({"user_id": qa_actor_id}),
        "auth_challenges": db.auth_challenges.count_documents({"user_id": qa_actor_id}),
    }

    mongo.close()
    os.remove(STATE_PATH)
    print(json.dumps({"owner_exists": owner_exists, "qa_left": qa_left}))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "seed"
    if action == "seed":
        seed()
    elif action == "verify_customer":
        verify_customer()
    elif action == "mark_customer":
        if len(sys.argv) < 3:
            raise SystemExit("Usage: iteration9_targeted_vies_fixture.py mark_customer <customer_id>")
        mark_customer(sys.argv[2])
    elif action == "cleanup":
        cleanup()
    else:
        raise SystemExit("Usage: iteration9_targeted_vies_fixture.py [seed|verify_customer|mark_customer|cleanup]")