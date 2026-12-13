# Abandoned Shop Cart Notifications

The Shop saved-cart reminder uses the existing saved-cart collection and notification delivery pipeline. It does not create a second cart store or send marketing campaigns.

## Scheduled trigger

Configure one hourly Hostinger cron/webhook schedule to call:

- Method: `POST`
- Path: `/api/v1/shop/cron/abandoned-carts`
- Authorization: `Bearer <WEBHOOK_CRON_SECRET>`
- JSON body: `{"event":"schedule.triggered","run_id":"<unique-scheduler-run-id>"}`

The request may also include `X-Webhook-Id`; when present it is used as the idempotency key. Reusing a run ID is acknowledged as a duplicate and does not enqueue a second run.

## Eligibility and safeguards

- Only saved carts with an owner reference written by the updated portal save endpoint are eligible. Older carts without that reference are intentionally skipped.
- A cart must be unchanged and idle for at least one hour, contain still-published purchasable items, and remain within its normal expiry.
- A matching pending or paid checkout created after the saved-cart revision suppresses the reminder.
- A reminder is deduplicated by portal user, customer account and saved-cart revision tag. The notice, email and push are restricted to the user who owns that cart; other business team members cannot see or receive it.
- Portal notification feeds filter each category against its matching live permission (`file.read`, `support.read`, `licenses.read` or the same `finance.read` scope used by Shop order access) rather than treating `message.read` as blanket access.
- Customer and user in-app/email preferences are respected. Push uses the existing opt-in Expo device registry and durable push worker.
- Notification content contains no product prices, payment data or personal details. The web portal opens the existing Shop cart. Native push opens the read-only Shop saved-cart screen and provides a continuation link to the existing portal cart.
- The job records queued/completed/failed state in the existing cron-run collection.

## Delivery prerequisites

- Configure `WEBHOOK_CRON_SECRET` on the API host and the scheduler.
- Configure managed SMTP for email reminders.
- Configure EAS project ID plus `EXPO_PUSH_ENABLED=true` and `EXPO_PUSH_ACCESS_TOKEN` for native push delivery.
- Keep the schedule disabled until the release containing this endpoint is deployed and the required secrets are present.

No production schedule or provider credential is changed by this source-code pull request.
