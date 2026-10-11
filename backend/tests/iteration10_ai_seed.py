"""Seed/cleanup exact-ID QA fixtures for iteration10 AI gateway tests."""

from __future__ import annotations

import json
import os
import stat
import sys
import uuid
from datetime import datetime, timezone

import pyotp
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient


STATE_PATH = "/tmp/iteration10_ai_state.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db():
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    return env, mongo, mongo[env["DB_NAME"]]


def seed() -> None:
    env, mongo, db = _db()
    run = uuid.uuid4().hex[:10]

    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())

    admin_user_id = f"qa-it10-admin-{run}"
    admin_email = f"qa.it10.admin.{run}@example.com"
    admin_password = f"Qa!IT10Admin{run}Strong123"
    admin_secret = pyotp.random_base32()

    customer_id = f"qa-it10-customer-{run}"
    customer_user_id = f"qa-it10-customer-user-{run}"
    customer_email = f"qa.it10.customer.{run}@example.com"
    customer_password = f"Qa!IT10Cust{run}Strong123"

    now_iso = _now()

    db.users.insert_one(
        {
            "id": admin_user_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA IT10 Admin {run}",
            "email": admin_email,
            "password_hash": hasher.hash(admin_password),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(admin_secret.encode()).decode(),
            "security_version": 0,
            "email_verified": False,
        }
    )

    db.customers.insert_one(
        {
            "id": customer_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "business_name": f"QA IT10 Customer {run}",
            "name": f"QA Contact {run}",
            "email": customer_email,
            "phone": "",
            "country_code": "CY",
            "city": "Nicosia",
            "customer_type": "business",
            "status": "active",
            "owner_org_id": "rteq",
            "source": "qa",
            "vat_number": "",
            "marketing_consent": False,
        }
    )
    db.wallets.insert_one(
        {
            "id": f"qa-it10-wallet-{run}",
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": customer_id,
            "available": 0,
            "reserved": 0,
        }
    )
    db.users.insert_one(
        {
            "id": customer_user_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA IT10 Portal User {run}",
            "email": customer_email,
            "password_hash": hasher.hash(customer_password),
            "roles": ["customer"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [customer_id],
            "organization_id": customer_id,
            "mfa_enabled": False,
            "security_version": 0,
            "email_verified": False,
        }
    )

    state = {
        "run": run,
        "admin": {
            "id": admin_user_id,
            "email": admin_email,
            "password": admin_password,
            "totp_secret": admin_secret,
        },
        "customer": {
            "id": customer_id,
            "email": customer_email,
            "user_id": customer_user_id,
            "password": customer_password,
        },
    }

    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.chmod(STATE_PATH, stat.S_IRUSR | stat.S_IWUSR)
    mongo.close()
    print(STATE_PATH)


def cleanup() -> None:
    if not os.path.exists(STATE_PATH):
        return
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        state = json.load(f)

    env, mongo, db = _db()
    admin_id = state.get("admin", {}).get("id")
    admin_email = state.get("admin", {}).get("email")
    customer_id = state.get("customer", {}).get("id")
    customer_email = state.get("customer", {}).get("email")
    customer_user_id = state.get("customer", {}).get("user_id")

    if admin_id:
        db.sessions.delete_many({"user_id": admin_id})
        db.auth_challenges.delete_many({"user_id": admin_id})
        db.users.delete_many({"id": admin_id, "email": admin_email})

    if customer_user_id:
        db.sessions.delete_many({"user_id": customer_user_id})
        db.auth_challenges.delete_many({"user_id": customer_user_id})
        db.users.delete_many({"id": customer_user_id, "email": customer_email})

    if customer_id:
        for coll in (
            "customer_tools",
            "entitlements",
            "devices",
            "vehicles",
            "tickets",
            "file_orders",
            "wallet_entries",
            "customer_consents",
            "ai_conversations",
            "ai_messages",
            "ai_runs",
        ):
            db[coll].delete_many({"customer_id": customer_id})
        db.wallets.delete_many({"customer_id": customer_id})
        db.customers.delete_many({"id": customer_id, "email": customer_email})

    owner_email = (env.get("OWNER_EMAIL") or "").lower()
    owner_exists = bool(db.users.find_one({"email": owner_email}, {"_id": 0, "id": 1}))
    mongo.close()
    os.remove(STATE_PATH)
    print(json.dumps({"owner_exists": owner_exists}))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "seed"
    if action == "seed":
        seed()
    elif action == "cleanup":
        cleanup()
    else:
        raise SystemExit("Usage: iteration10_ai_seed.py [seed|cleanup]")
