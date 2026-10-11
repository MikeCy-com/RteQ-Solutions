"""Iteration15 UI seed: temporary file-service, migration item, and two portal users."""

import json
import uuid
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from dotenv import dotenv_values
from pymongo import MongoClient


def main() -> None:
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]
    run = uuid.uuid4().hex[:8]
    now_iso = datetime.now(timezone.utc).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()

    cid = "f2d20e89-bc0f-4f13-bd03-62ee37813f5e"
    customer = db.customers.find_one({"id": cid}, {"_id": 0})
    if not customer:
        db.customers.insert_one(
            {
                "id": cid,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "business_name": f"QA Browser Customer {run}",
                "name": "QA Browser",
                "email": f"qa.browser.customer.{run}@example.com",
                "phone": "+35722001000",
                "country_code": "CY",
                "city": "Nicosia",
                "customer_type": "business",
                "status": "active",
                "owner_org_id": "rteq",
                "source": "qa_fixture",
                "vat_number": "",
                "marketing_consent": False,
                "onboarding_state": "ready",
                "portal_enabled": True,
                "support_enabled": True,
                "file_services_enabled": True,
                "wallet_enabled": True,
                "notification_in_app": True,
            }
        )
    else:
        db.customers.update_one(
            {"id": cid},
            {
                "$set": {
                    "portal_enabled": True,
                    "status": "active",
                    "support_enabled": True,
                    "file_services_enabled": True,
                    "wallet_enabled": True,
                    "notification_in_app": True,
                    "updated_at": now_iso,
                }
            },
        )

    if not db.wallets.find_one({"customer_id": cid}, {"_id": 0, "id": 1}):
        db.wallets.insert_one(
            {
                "id": f"qa-it15-ui-wallet-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": cid,
                "available": 0,
                "reserved": 0,
            }
        )

    service_id = f"qa-it15-ui-service-{run}"
    db.file_services.insert_one(
        {
            "id": service_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": {"en": "QA TEMP File Service", "el": "QA TEMP File Service"},
            "description": {"en": "Temporary UI test service", "el": "Temporary UI test service"},
            "token_price": 123,
            "category": "qa-temp",
            "status": "active",
            "requires_file": True,
            "fields": [
                {"key": "vin", "label": {"en": "VIN", "el": "VIN"}, "type": "text", "required": True},
                {
                    "key": "fuel",
                    "label": {"en": "Fuel", "el": "Fuel"},
                    "type": "select",
                    "required": True,
                    "options": ["diesel", "petrol"],
                },
                {"key": "bench", "label": {"en": "Bench mode", "el": "Bench mode"}, "type": "checkbox", "required": True},
            ],
            "created_by": "qa-it7-ui-super-admin-cd8121ec",
        }
    )

    tool_id = f"qa-it15-ui-tool-{run}"
    device_id = f"qa-it15-ui-device-{run}"
    db.customer_tools.insert_one(
        {
            "id": tool_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": cid,
            "name": "QA Mapping Tool",
            "brand": "TOPDON",
            "serial_number": f"IT15-MAP-{run}",
            "status": "active",
            "remote_endpoints": [],
        }
    )
    db.devices.insert_one(
        {
            "id": device_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": cid,
            "name": "QA Legacy Device",
            "platform": "windows",
            "teamviewer_id": "444 555 666",
        }
    )
    db.customer_migration_review.insert_one(
        {
            "id": f"device:{device_id}",
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": cid,
            "kind": "device",
            "source_id": device_id,
            "state": "pending",
            "reason": "Iteration15 mapping verification",
        }
    )

    hasher = PasswordHasher()
    user1_id = f"qa-it15-ui-user1-{run}"
    user2_id = f"qa-it15-ui-user2-{run}"
    user1_email = f"qa.it15.ui.user1.{run}@example.com"
    user2_email = f"qa.it15.ui.user2.{run}@example.com"
    user1_password = f"Qa!It15UiU1{run}Strong123"
    user2_password = f"Qa!It15UiU2{run}Strong123"

    db.users.insert_many(
        [
            {
                "id": user1_id,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "name": "QA IT15 UI User1",
                "email": user1_email,
                "password_hash": hasher.hash(user1_password),
                "roles": ["customer"],
                "grants": [],
                "denials": [],
                "status": "active",
                "language": "en",
                "customer_ids": [cid],
                "organization_id": cid,
                "mfa_enabled": False,
                "security_version": 0,
            },
            {
                "id": user2_id,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "name": "QA IT15 UI User2",
                "email": user2_email,
                "password_hash": hasher.hash(user2_password),
                "roles": ["customer"],
                "grants": [],
                "denials": [],
                "status": "active",
                "language": "en",
                "customer_ids": [cid],
                "organization_id": cid,
                "mfa_enabled": False,
                "security_version": 0,
            },
        ]
    )
    db.customer_contacts.insert_many(
        [
            {
                "id": f"qa-it15-ui-contact1-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": cid,
                "name": "QA UI Contact 1",
                "email": f"qa.it15.ui.contact1.{run}@example.com",
                "portal_user_id": user1_id,
                "portal_enabled": True,
                "portal_permissions": ["customer.read", "message.read"],
            },
            {
                "id": f"qa-it15-ui-contact2-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": cid,
                "name": "QA UI Contact 2",
                "email": f"qa.it15.ui.contact2.{run}@example.com",
                "portal_user_id": user2_id,
                "portal_enabled": True,
                "portal_permissions": ["customer.read", "message.read"],
            },
        ]
    )

    notice_id = f"qa-it15-ui-notice-{run}"
    db.notifications.insert_one(
        {
            "id": notice_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": cid,
            "kind": "license_expiry",
            "title": "QA UI Expiry Notice",
            "days_remaining": 7,
            "license_id": f"qa-it15-ui-license-{run}",
            "license_domain": "entitlements",
            "expires_at": future,
            "channel": "in_app",
            "status": "available",
            "read_by": [],
        }
    )

    manifest = {
        "run": run,
        "customer_id": cid,
        "service_id": service_id,
        "tool_id": tool_id,
        "device_id": device_id,
        "notice_id": notice_id,
        "user1": {"id": user1_id, "email": user1_email, "password": user1_password},
        "user2": {"id": user2_id, "email": user2_email, "password": user2_password},
    }
    with open("/tmp/iteration15_ui_seed.json", "w", encoding="utf-8") as handle:
        json.dump(manifest, handle)

    print(json.dumps(manifest))
    mongo.close()


if __name__ == "__main__":
    main()
