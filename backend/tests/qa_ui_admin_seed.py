"""Idempotent seed for a temporary QA super-admin used for preview UI checks (preview DB only)."""

import sys

from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient

USER_ID = "qa-ui-super-admin"
EMAIL = "qa.ui.admin@example.com"
PASSWORD = "QaUiAdmin!2026Strong"
TOTP_SECRET = "JBSWY3DPEHPK3PXPQAUIADMINSTRONGK"


def main() -> None:
    env = dotenv_values("/app/backend/.env")
    db = MongoClient(env["MONGO_URL"])[env["DB_NAME"]]
    if len(sys.argv) > 1 and sys.argv[1] == "cleanup":
        db.users.delete_one({"id": USER_ID})
        db.sessions.delete_many({"user_id": USER_ID})
        print("removed")
        return
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())
    doc = {
        "id": USER_ID,
        "created_at": "2026-09-01T00:00:00+00:00",
        "updated_at": "2026-09-01T00:00:00+00:00",
        "record_version": 1,
        "name": "QA UI Admin",
        "email": EMAIL,
        "password_hash": PasswordHasher().hash(PASSWORD),
        "roles": ["super_admin"],
        "grants": [],
        "denials": [],
        "status": "active",
        "language": "en",
        "customer_ids": [],
        "organization_id": "rteq",
        "mfa_enabled": True,
        "mfa_secret": crypto.encrypt(TOTP_SECRET.encode()).decode(),
        "security_version": 0,
        "email_verified": False,
    }
    db.users.replace_one({"id": USER_ID}, doc, upsert=True)
    print("seeded", EMAIL)


if __name__ == "__main__":
    main()
