"""Seed/cleanup targeted QA user for iteration7 UI checks."""

import json
import os
import sys
import uuid

import pyotp
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient


STATE_PATH = "/tmp/iteration7_ui_state.json"


def seed() -> None:
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]

    run = uuid.uuid4().hex[:8]
    user_id = f"qa-it7-ui-super-admin-{run}"
    email = f"qa.it7.ui.superadmin.{run}@example.com"
    password = f"Qa!UI{run}StrongPass123"
    secret = pyotp.random_base32()

    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())

    db.users.insert_one(
        {
            "id": user_id,
            "created_at": "2026-02-01T00:00:00+00:00",
            "updated_at": "2026-02-01T00:00:00+00:00",
            "record_version": 1,
            "name": "QA IT7 UI Super Admin",
            "email": email,
            "password_hash": hasher.hash(password),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(secret.encode()).decode(),
            "security_version": 0,
            "email_verified": False,
        }
    )

    with open(STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "run": run,
                "user_id": user_id,
                "email": email,
                "password": password,
                "secret": secret,
                "created_customer_ids": [],
            },
            handle,
        )

    print(STATE_PATH)


def cleanup() -> None:
    if not os.path.exists(STATE_PATH):
        return
    with open(STATE_PATH, "r", encoding="utf-8") as handle:
        state = json.load(handle)

    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]

    user_id = state.get("user_id")
    customer_ids = state.get("created_customer_ids", [])
    run = state.get("run", "")

    if user_id:
        db.sessions.delete_many({"user_id": user_id})
        db.auth_challenges.delete_many({"user_id": user_id})
        db.vies_checks.delete_many({"actor_id": user_id})
        db.users.delete_one({"id": user_id})

    if customer_ids:
        db.customers.delete_many({"id": {"$in": customer_ids}})
        db.wallets.delete_many({"customer_id": {"$in": customer_ids}})

    # Exact iteration7 UI customer emails created by this run.
    if run:
        emails = [
            f"qa.it7.ui.customer.{run}@example.com",
            f"qa.it7.ui.customerdup.{run}@example.com",
            f"qa.it7.ui.individual.{run}@example.com",
        ]
        rows = list(db.customers.find({"email": {"$in": emails}}, {"_id": 0, "id": 1}))
        ids = [r["id"] for r in rows if r.get("id")]
        if ids:
            db.customers.delete_many({"id": {"$in": ids}})
            db.wallets.delete_many({"customer_id": {"$in": ids}})

    mongo.close()
    os.remove(STATE_PATH)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "seed"
    if action == "seed":
        seed()
    elif action == "cleanup":
        cleanup()
    else:
        raise SystemExit("Usage: iteration7_ui_seed.py [seed|cleanup]")
