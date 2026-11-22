"""Permission-limited operational view and retry for customer email notices."""
import logging
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from auth import current_user, notification_email_context
from core import Result, audit, db, fail, now, rate_limit, require, staff
from email_delivery import smtp_configured
from email_retry import MAX_MANUAL_NOTIFICATION_RETRIES, manual_notification_retry_allowed

router = APIRouter()


class EmailRetryRequest(BaseModel):
    reason: str = Field(min_length=8, max_length=500)


def _job_summary(job, relay_ready):
    return {
        "id": job.get("id"),
        "kind": job.get("kind"),
        "state": job.get("state"),
        "attempts": int(job.get("attempts") or 0),
        "manual_retry_count": int(job.get("manual_retry_count") or 0),
        "manual_retry_limit": MAX_MANUAL_NOTIFICATION_RETRIES if job.get("kind") == "notification" else 0,
        "retryable": bool(relay_ready and manual_notification_retry_allowed(job)),
        "created_at": job.get("created_at"),
        "updated_at": job.get("updated_at"),
        "sent_at": job.get("sent_at"),
        "next_attempt_at": job.get("next_attempt_at"),
        "token_expires_at": job.get("token_expires_at"),
        "last_error": job.get("last_error"),
    }


async def _authorize(user):
    if not staff(user):
        fail(403, "STAFF_ONLY", "Email delivery operations are available to staff only.")
    await require(user, "settings.write")


@router.get("/admin/email-outbox", response_model=Result)
async def list_email_outbox(
    state: Literal["pending", "retry", "sending", "sent", "dead", "expired", "cancelled"] | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
):
    await _authorize(user)
    query = {"state": state} if state else {}
    projection = {
        "_id": 0,
        "id": 1,
        "kind": 1,
        "state": 1,
        "attempts": 1,
        "manual_retry_count": 1,
        "created_at": 1,
        "updated_at": 1,
        "sent_at": 1,
        "next_attempt_at": 1,
        "token_expires_at": 1,
        "last_error": 1,
    }
    from delivery_settings import smtp_delivery_ready
    relay_ready = await smtp_delivery_ready()
    rows = await db.account_email_outbox.find(query, projection).sort("created_at", -1).limit(limit).to_list(limit)
    return {
        "items": [_job_summary(row, relay_ready) for row in rows],
        "smtp_configured": relay_ready,
        "manual_retry_limit": MAX_MANUAL_NOTIFICATION_RETRIES,
    }


@router.post("/admin/email-outbox/{job_id}/retry", response_model=Result)
async def retry_email_outbox_job(job_id: str, body: EmailRetryRequest, user=Depends(current_user)):
    await _authorize(user)
    await rate_limit("email-outbox-retry:" + user["id"], 5, 60)
    from delivery_settings import smtp_delivery_ready
    if not await smtp_delivery_ready():
        fail(409, "EMAIL_NOT_CONFIGURED", "Configure the SMTP relay and public application URL before retrying delivery.")

    job = await db.account_email_outbox.find_one(
        {"id": job_id},
        {"_id": 0, "id": 1, "kind": 1, "state": 1, "attempts": 1, "manual_retry_count": 1,
         "token_expires_at": 1, "delivery_id": 1, "user_id": 1, "customer_id": 1, "notification_id": 1,
         "delivery_key": 1},
    )
    if not job:
        fail(404, "NOT_FOUND", "Email delivery job not found.")
    if job.get("kind") != "notification":
        fail(409, "EMAIL_LINK_MUST_BE_REISSUED", "Verification and password-reset messages must be requested again by the account holder.")
    if not manual_notification_retry_allowed(job):
        fail(409, "EMAIL_NOT_RETRYABLE", "Only an unexpired failed customer notification can be retried, up to the manual retry limit.")
    if not await notification_email_context(job):
        fail(409, "EMAIL_RECIPIENT_NOT_ELIGIBLE", "The recipient is no longer eligible for this notification.")

    attempts = job.get("attempts")
    retry_count = int(job.get("manual_retry_count") or 0)
    guard = {"id": job_id, "kind": "notification", "state": "dead"}
    if attempts is not None:
        guard["attempts"] = attempts
    if retry_count:
        guard["manual_retry_count"] = retry_count
    else:
        guard["$or"] = [{"manual_retry_count": 0}, {"manual_retry_count": {"$exists": False}}]

    current = now()
    reason = body.reason.strip()
    if len(reason) < 8:
        fail(422, "INVALID_REASON", "Provide a reason of at least 8 characters.")
    await audit(
        user,
        "email.outbox.retry_requested",
        "account_email_outbox",
        job_id,
        before={"state": "dead", "attempts": int(attempts or 0), "manual_retry_count": retry_count},
        after={"state": "retry", "manual_retry_count": retry_count + 1, "reason": reason},
    )
    changed = await db.account_email_outbox.update_one(
        guard,
        {"$set": {"state": "retry", "attempts": 0, "manual_retry_count": retry_count + 1,
                  "next_attempt_at": current, "updated_at": current},
         "$unset": {"last_error": "", "purge_at": "", "lease_expires_at": "", "lease_token": ""}},
    )
    if not changed.modified_count:
        fail(409, "EMAIL_NOT_RETRYABLE", "This email delivery job changed before the retry could be queued.")

    if job.get("delivery_id"):
        try:
            await db.notification_deliveries.update_one(
                {"id": job["delivery_id"]},
                {"$set": {"state": "queued", "attempts": 0, "manual_retry_count": retry_count + 1,
                          "next_attempt_at": current, "updated_at": current},
                 "$unset": {"last_error": ""}},
            )
        except Exception as exc:
            logging.warning("email_delivery_state_sync_failed error_type=%s", type(exc).__name__)

    row = await db.account_email_outbox.find_one({"id": job_id}, {"_id": 0})
    return {**_job_summary(row, True), "queued": True}
