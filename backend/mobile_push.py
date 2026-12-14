"""Privacy-safe Expo push delivery for opted-in customer/dealer mobile sessions."""
import asyncio
import json
import logging
import os
import re
import secrets
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from auth import current_user, crypto
from core import Input, Result, audit, customer_scope, db, digest, document, fail, now, rate_limit
from notification_policy import notification_preferences,portal_notice_permission,portal_notice_customer_scope,portal_notice_record_allowed

router = APIRouter()
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
EXPO_RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
EXPO_TOKEN_RE = re.compile(r"^(?:Exponent|Expo)PushToken\[[A-Za-z0-9_-]{5,200}\]$")
MAX_ATTEMPTS = 5
POLL_SECONDS = 4


def push_configured(environ=None):
    env = os.environ if environ is None else environ
    return env.get("EXPO_PUSH_ENABLED", "").strip().lower() == "true" and bool(
        env.get("EXPO_PUSH_ACCESS_TOKEN", "").strip()
    )


class PushDeviceRegistration(Input):
    token: str = Field(min_length=20, max_length=240, pattern=EXPO_TOKEN_RE.pattern)
    installation_id: str = Field(min_length=12, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")
    platform: Literal["android", "ios"]


class PushDeviceRemoval(Input):
    installation_id: str = Field(min_length=12, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")


def portal_mobile_user(user):
    roles = set(user.get("roles") or [])
    return (
        bool(roles)
        and roles.issubset({"customer", "dealer"})
        and user.get("_session", {}).get("client_type") == "mobile"
    )


def require_push_configured():
    if not push_configured():
        fail(503, "PUSH_UNAVAILABLE", "Mobile push delivery is not configured.")


@router.post("/mobile/push/device", response_model=Result)
async def register_push_device(body: PushDeviceRegistration, user=Depends(current_user)):
    if not portal_mobile_user(user):
        fail(403, "PORTAL_MOBILE_ONLY", "Push registration is available to customer and dealer mobile sessions only.")
    require_push_configured()
    if not notification_preferences(user)["push"] or not notification_preferences(user)["in_app"]:
        fail(409, "PUSH_NOT_ENABLED", "Enable in-app and push notifications before registering this device.")
    await rate_limit("mobile-push-register:" + user["id"], 20, 3600)

    token_hash = digest(body.token)
    row = document(
        user_id=user["id"],
        installation_id=body.installation_id,
        token_hash=token_hash,
        token_ciphertext=crypto.encrypt(body.token.encode()).decode(),
        platform=body.platform,
        active=True,
        last_seen_at=now(),
        revoked_at=None,
    )
    token_owner = await db.mobile_push_devices.find_one(
        {"token_hash": token_hash, "active": True},
        {"_id": 0, "id": 1, "user_id": 1, "installation_id": 1},
    )
    installation_owner = await db.mobile_push_devices.find_one(
        {"user_id": user["id"], "installation_id": body.installation_id},
        {"_id": 0, "id": 1, "token_hash": 1},
    )
    saved_id = installation_owner["id"] if installation_owner else token_owner["id"] if token_owner else row["id"]
    other_ids = {item["id"] for item in (token_owner, installation_owner) if item and item["id"] != saved_id}
    if other_ids:
        await db.mobile_push_devices.update_many(
            {"id": {"$in": list(other_ids)}},
            {"$set": {"active": False, "revoked_at": now(), "revoked_reason": "device_token_rotated", "updated_at": now()}},
        )
    try:
        await db.mobile_push_devices.update_one(
            {"id": saved_id},
            {"$set": {
                "id": saved_id,
                "user_id": user["id"],
                "installation_id": body.installation_id,
                "token_hash": token_hash,
                "token_ciphertext": row["token_ciphertext"],
                "platform": body.platform,
                "active": True,
                "last_seen_at": row["last_seen_at"],
                "revoked_at": None,
                "updated_at": row["updated_at"],
            }, "$setOnInsert": {"created_at": row["created_at"], "record_version": 1}},
            upsert=not bool(token_owner or installation_owner),
        )
    except DuplicateKeyError:
        fail(409, "PUSH_DEVICE_CHANGED", "The push device changed. Register it again.")
    saved = await db.mobile_push_devices.find_one(
        {"token_hash": token_hash, "user_id": user["id"]}, {"_id": 0, "id": 1}
    )
    if not saved:
        fail(409, "PUSH_DEVICE_CHANGED", "The push device changed. Register it again.")
    await audit(user, "mobile.push_device_registered", "mobile_push_device", saved["id"], after={"platform": body.platform})
    return {"ok": True}


@router.delete("/mobile/push/device", response_model=Result)
async def remove_push_device(body: PushDeviceRemoval, user=Depends(current_user)):
    if not portal_mobile_user(user):
        fail(403, "PORTAL_MOBILE_ONLY", "Push registration is available to customer and dealer mobile sessions only.")
    await rate_limit("mobile-push-remove:" + user["id"], 30, 3600)
    result = await db.mobile_push_devices.update_one(
        {"user_id": user["id"], "installation_id": body.installation_id, "active": True},
        {"$set": {"active": False, "revoked_at": now(), "updated_at": now()}},
    )
    if result.modified_count:
        await audit(user, "mobile.push_device_removed", "mobile_push_device", body.installation_id)
    return {"ok": True}


async def disable_user_push_devices(user_id, reason="preference_disabled"):
    await db.mobile_push_devices.update_many(
        {"user_id": user_id, "active": True},
        {"$set": {"active": False, "revoked_at": now(), "revoked_reason": reason, "updated_at": now()}},
    )


async def queue_notice_push(notice, customer_id, session=None):
    """Create one durable, idempotent push job per opted-in portal device."""
    if not push_configured() or not customer_id or not notice.get("id"):
        return 0
    customer = await db.customers.find_one(
        {"id": customer_id, "status": "active", "portal_enabled": {"$ne": False}, "notification_in_app": {"$ne": False}},
        {"_id": 0, "id": 1}, session=session,
    )
    if not customer:
        return 0
    contact_ids = await db.customer_contacts.distinct(
        "portal_user_id", {"customer_id": customer_id, "portal_enabled": True}, session=session
    )
    user_query = {
        "status": "active",
        "$or": [{"customer_ids": customer_id}, {"id": {"$in": contact_ids}}],
    }
    if notice.get("recipient_user_id"):
        user_query["id"] = notice["recipient_user_id"]
    users = await db.users.find(user_query, {"_id": 0, "id": 1, "roles": 1, "customer_ids": 1,
        "organization_id": 1, "grants": 1, "denials": 1, "_role_capability_overrides": 1, "notification_preferences": 1}, session=session).limit(500).to_list(500)
    queued = 0
    for recipient in users:
        roles = set(recipient.get("roles") or [])
        preferences = notification_preferences(recipient)
        if not roles or not roles.issubset({"customer", "dealer"}) or "message.read" in recipient.get("denials", []) or not preferences["in_app"] or not preferences["push"]:
            continue
        scope = await customer_scope(recipient, "message.read")
        accessible = await db.customers.find_one(
            {"$and": [scope, {"id": customer_id, "status": "active", "portal_enabled": {"$ne": False}}]},
            {"_id": 0, "id": 1}, session=session,
        )
        if not accessible:
            continue
        permission_scope = await portal_notice_customer_scope(recipient, notice.get("kind"))
        if permission_scope is None:
            continue
        permitted = await db.customers.find_one(
            {"$and": [permission_scope, {"id": customer_id, "status": "active"}]},
            {"_id": 0, "id": 1}, session=session,
        )
        if not permitted:
            continue
        if not await portal_notice_record_allowed(recipient, notice, database=db, session=session):
            continue
        devices = await db.mobile_push_devices.find(
            {"user_id": recipient["id"], "active": True},
            {"_id": 0, "id": 1}, session=session,
        ).limit(20).to_list(20)
        for device in devices:
            key = f"push:{notice['id']}:{recipient['id']}:{device['id']}"
            job = document(
                dedupe_key=key,
                notice_id=notice["id"],
                user_id=recipient["id"],
                device_id=device["id"],
                state="queued",
                attempts=0,
                available_at=now(),
                lease_until="",
            )
            await db.mobile_push_jobs.update_one(
                {"dedupe_key": key}, {"$setOnInsert": job}, upsert=True, session=session
            )
            queued += 1
    return queued


def expo_payload(token, language="en", notice_id="", notice=None):
    # Lock-screen text and data stay generic; users must sign in to read the notice.
    greek = language == "el"
    data = {"screen": "notifications", "notice_id": notice_id}
    notice = notice if isinstance(notice, dict) else {}
    if notice.get("kind") in ("file_order_status", "file_order_question") and isinstance(notice.get("order_id"), str):
        data.update(target_screen="file_order", target_id=notice["order_id"])
    elif notice.get("kind") == "support_ticket_reply" and isinstance(notice.get("ticket_id"), str):
        data.update(target_screen="support_ticket", target_id=notice["ticket_id"])
    elif notice.get("kind") == "shop_shipment_update" and isinstance(notice.get("order_id"), str):
        data.update(target_screen="shop_order", target_id=notice["order_id"])
    elif notice.get("kind") == "abandoned_cart":
        data.update(target_screen="shop_cart")
    return {
        "to": token,
        "title": "RTEQ · Νέα ενημέρωση" if greek else "RTEQ · New update",
        "body": "Συνδεθείτε για να δείτε την ενημέρωση." if greek else "Sign in to view your update.",
        "sound": "default",
        "channelId": "rteq-updates",
        "data": data,
    }


def _send_expo_payload(payload, environ=None):
    env = os.environ if environ is None else environ
    request = urllib.request.Request(
        EXPO_PUSH_URL,
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": "Bearer " + env["EXPO_PUSH_ACCESS_TOKEN"].strip(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.loads(response.read(65536).decode("utf-8"))
            if not isinstance(body, dict):
                return {"ok": False, "error": "InvalidResponse"}
            tickets = body.get("data")
            ticket = tickets[0] if isinstance(tickets, list) and tickets else tickets
            if not isinstance(ticket, dict):
                return {"ok": False, "error": "InvalidResponse"}
            if ticket.get("status") == "ok":
                ticket_id = ticket.get("id")
                if isinstance(ticket_id, str) and ticket_id:
                    return {"ok": True, "ticket_id": ticket_id}
                return {"ok": False, "error": "InvalidResponse", "retryable": True}
            details = ticket.get("details") if isinstance(ticket.get("details"), dict) else {}
            return {"ok": False, "error": str(details.get("error") or ticket.get("message") or "PushRejected")[:80]}
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read(65536).decode("utf-8"))
            error = str(payload.get("errors", [{}])[0].get("code") or payload.get("message") or "HTTPError")[:80]
        except Exception:
            error = "HTTPError"
        return {"ok": False, "error": error, "retryable": exc.code >= 500 or exc.code == 429}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "retryable": True}


def _send_expo_receipts(ticket_ids, environ=None):
    env = os.environ if environ is None else environ
    request = urllib.request.Request(
        EXPO_RECEIPTS_URL,
        data=json.dumps({"ids": ticket_ids}, separators=(",", ":")).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": "Bearer " + env["EXPO_PUSH_ACCESS_TOKEN"].strip(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.loads(response.read(262144).decode("utf-8"))
            receipts = body.get("data") if isinstance(body, dict) else None
            return {"ok": isinstance(receipts, dict), "receipts": receipts if isinstance(receipts, dict) else {}}
    except Exception as exc:
        return {"ok": False, "receipts": {}, "error": type(exc).__name__}


async def send_expo_payload(payload):
    return await asyncio.to_thread(_send_expo_payload, payload)


async def send_expo_receipts(ticket_ids):
    return await asyncio.to_thread(_send_expo_receipts, ticket_ids)


async def claim_job():
    stamp = now()
    lease_until = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    return await db.mobile_push_jobs.find_one_and_update(
        {"$or": [
            {"state": {"$in": ["queued", "retry"]}, "available_at": {"$lte": stamp}},
            {"state": "leased", "lease_until": {"$lte": stamp}},
        ]},
        {"$set": {"state": "leased", "lease_until": lease_until, "lease_id": secrets.token_hex(16), "updated_at": stamp}},
        sort=[("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )


async def process_one():
    job = await claim_job()
    if not job:
        return False
    lease = {"id": job["id"], "state": "leased", "lease_id": job["lease_id"]}
    device = await db.mobile_push_devices.find_one(
        {"id": job["device_id"], "user_id": job["user_id"], "active": True}, {"_id": 0}
    )
    user = await db.users.find_one({"id": job["user_id"], "status": "active"}, {"_id": 0, "id": 1,
        "language": 1, "roles": 1, "customer_ids": 1, "organization_id": 1, "grants": 1, "denials": 1,
        "notification_preferences": 1, "_role_capability_overrides": 1})
    notice = await db.notifications.find_one({"id": job["notice_id"], "channel": "in_app", "$or": [{"recipient_user_id": {"$exists": False}}, {"recipient_user_id": job["user_id"]}]}, {"_id": 0, "id": 1, "customer_id": 1, "kind": 1, "order_id": 1, "ticket_id": 1, "recipient_user_id": 1})
    preferences = notification_preferences(user or {})
    roles = set((user or {}).get("roles") or [])
    if not device or not user or not notice or not roles.issubset({"customer", "dealer"}) or not roles or "message.read" in user.get("denials", []) or not preferences["in_app"] or not preferences["push"]:
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "cancelled", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    scope = await customer_scope(user, "message.read")
    accessible = await db.customers.find_one(
        {"$and": [scope, {"id": notice.get("customer_id"), "status": "active", "portal_enabled": {"$ne": False}}]},
        {"_id": 0, "id": 1},
    )
    if not accessible:
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "cancelled", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    # Re-check the category-specific live capability immediately before delivery.
    if notice.get("recipient_user_id") and notice["recipient_user_id"] != user["id"]:
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "cancelled", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    permission_scope = await portal_notice_customer_scope(user, notice.get("kind"))
    if permission_scope is None or not await db.customers.find_one(
        {"$and": [permission_scope, {"id": notice.get("customer_id"), "status": "active", "portal_enabled": {"$ne": False}}]},
        {"_id": 0, "id": 1},
    ):
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "cancelled", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    if not await portal_notice_record_allowed(user, notice, database=db):
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "cancelled", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    try:
        token = crypto.decrypt(device["token_ciphertext"].encode()).decode()
    except Exception:
        await db.mobile_push_devices.update_one({"id": device["id"], "active": True}, {"$set": {"active": False, "revoked_at": now(), "revoked_reason": "token_decryption_failed"}})
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "failed", "error_code": "TOKEN_UNAVAILABLE", "completed_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": ""}})
        return True
    result = await send_expo_payload(expo_payload(token, user.get("language", "en"), notice["id"], notice))
    if result.get("ok"):
        await db.mobile_push_jobs.update_one(lease, {"$set": {"state": "accepted", "provider_ticket_id": result.get("ticket_id", ""), "accepted_at": now(), "updated_at": now()}, "$unset": {"lease_id": "", "lease_until": "", "error_code": ""}})
        return True
    if result.get("error") == "DeviceNotRegistered":
        await db.mobile_push_devices.update_one({"id": device["id"], "active": True}, {"$set": {"active": False, "revoked_at": now(), "revoked_reason": "provider_unregistered"}})
    attempts = int(job.get("attempts", 0)) + 1
    retryable = result.get("retryable", True) and attempts < MAX_ATTEMPTS and result.get("error") != "DeviceNotRegistered"
    if retryable:
        available_at = (datetime.now(timezone.utc) + timedelta(seconds=min(3600, 15 * (2 ** (attempts - 1))))).isoformat()
        update = {"state": "retry", "attempts": attempts, "available_at": available_at, "error_code": result.get("error", "PushFailed")[:80], "updated_at": now()}
    else:
        update = {"state": "failed", "attempts": attempts, "error_code": result.get("error", "PushFailed")[:80], "completed_at": now(), "updated_at": now()}
    await db.mobile_push_jobs.update_one(lease, {"$set": update, "$unset": {"lease_id": "", "lease_until": ""}})
    return True


async def process_receipts():
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    stamp = now()
    rows = await db.mobile_push_jobs.find(
        {"state": "accepted", "provider_ticket_id": {"$type": "string", "$ne": ""},
         "accepted_at": {"$lte": cutoff},
         "$or": [{"receipt_next_check_at": {"$exists": False}}, {"receipt_next_check_at": {"$lte": stamp}}]},
        {"_id": 0, "id": 1, "provider_ticket_id": 1, "device_id": 1, "receipt_checks": 1},
    ).sort("accepted_at", 1).limit(100).to_list(100)
    if not rows:
        return False
    response = await send_expo_receipts([row["provider_ticket_id"] for row in rows])
    receipts = response.get("receipts", {})
    for row in rows:
        receipt = receipts.get(row["provider_ticket_id"]) if response.get("ok") else None
        checks = int(row.get("receipt_checks", 0)) + 1
        if not receipt:
            if checks >= 5:
                update = {"state": "receipt_unknown", "receipt_checks": checks,
                          "receipt_checked_at": now(), "updated_at": now()}
            else:
                next_check = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
                update = {"receipt_checks": checks, "receipt_next_check_at": next_check, "updated_at": now()}
        elif receipt.get("status") == "ok":
            update = {"state": "handed_off", "receipt_status": "ok", "receipt_checks": checks,
                      "receipt_checked_at": now(), "updated_at": now()}
        else:
            details = receipt.get("details") if isinstance(receipt.get("details"), dict) else {}
            error = str(details.get("error") or receipt.get("message") or "ReceiptError")[:80]
            if error == "DeviceNotRegistered":
                await db.mobile_push_devices.update_one(
                    {"id": row["device_id"], "active": True},
                    {"$set": {"active": False, "revoked_at": now(), "revoked_reason": "provider_unregistered"}},
                )
            update = {"state": "failed", "error_code": error, "receipt_status": "error",
                      "receipt_checks": checks, "receipt_checked_at": now(), "completed_at": now(), "updated_at": now()}
        await db.mobile_push_jobs.update_one({"id": row["id"], "state": "accepted"}, {"$set": update})
    return True


async def run_worker():
    while True:
        try:
            if not push_configured():
                await asyncio.sleep(POLL_SECONDS)
                continue
            did_work = False
            for _ in range(50):
                if not await process_one():
                    break
                did_work = True
            if await process_receipts():
                did_work = True
            if not did_work:
                await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning("mobile_push_worker_failed error_type=%s", type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)


async def disable_push_preference(user_id):
    await disable_user_push_devices(user_id)


async def enable_push_preference(user):
    if not push_configured():
        fail(503, "PUSH_UNAVAILABLE", "Mobile push delivery is not configured.")
    if not portal_mobile_user(user):
        fail(403, "PORTAL_MOBILE_ONLY", "Push notifications are available to customer and dealer mobile sessions only.")
