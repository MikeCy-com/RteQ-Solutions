# Multi-location hourly event booking

Event creation/editing (Website CMS → Events → Event details) supports multiple **location/date schedules** with **+ Add location** and **Another date here**. Each schedule has its own English/Greek venue, date, local start and end time, and per-hour capacity. The CMS derives full 60-minute appointment slots on save; e.g. 10:00–13:00 yields 10:00, 11:00, 12:00.

The schedules are an editor abstraction over the existing published `event_sessions` array, rather than a second booking model. The existing registration form continues to ask for **location → date → time**, and posts the selected published session ID to the API, where capacity and duplicate registrations are already enforced.

- Local schedule entry is in `Europe/Nicosia` (same civil time rules as Greece). Invalid and ambiguous daylight-saving transition times are rejected, not silently offset by the editor computer's timezone.
- Each schedule must contain bilingual venue names, a valid date and at least one complete hour. Start/end must form an integer number of 60-minute slots. Maximum 30 location/date schedules, 200 generated slots per event.
- New schedules default to **1 booking per hour**, configurable. 0 means unlimited registrations per slot.
- The first upcoming slot determines primary event date/venue fields on save. The latest slot end determines the event end. When no schedules are configured, the original single-date primary venue booking continues to work.
- On an unrelated CMS save, existing sessions are passed through unchanged. When editing schedules, existing slot IDs are retained for matching start instants to preserve booking identity; removing/moving slots is subject to the existing reschedule acceptance/review process.
- On loading an existing event, adjacent compatible one-hour sessions are grouped into editable schedules. Older individually configured sessions are preserved unless the schedule editor is changed.
- A CMS draft save does not update the public registration page until the event revision is published using normal review controls.
- A published event with previously accepted bookings must be reviewed for schedule changes; do not bypass staff approval and recipient acceptance.

Verification: run frontend tests and build, backend registration tests, and staging create/edit/publish/register in EN/EL with multiple dates and locations, and check no booking oversubscription. Production deployment is not implied by merging.


## Durable registration follow-up after publication changes

Whenever a previously published event is **published again, withdrawn or archived**, the same database update that commits the publication also stores a `reconciliation_pending` marker containing the new revision, former event status and action. The server attempts to mark affected accepted registrations for staff follow-up immediately. If the database or reconciliation step fails, the marker persists.

A bounded backend worker retries pending event revisions every 60 seconds, including after API container restarts. On success the marker is cleared **only for its own revision**, preventing a stale worker from clearing a newer change. The operations alert `event_publication_reconciliation_pending` directs staff to the Website workspace if any jobs remain pending. Reconciliation is idempotent and quarantines pending automation reminders when an agreed appointment changes.

**No automatic customer notification is sent by reconciliation.** A staff member must review changed appointments and use the existing approved schedule-acceptance workflow. This recovery does not guarantee SMTP delivery or recipient acceptance. Manual staging acceptance should exercise publish → registered booking → reschedule/withdraw → contact-required flag → staff review, plus a simulated reconciliation failure and successful retry.

The same change also makes the Hostinger image-only API dependency install sensitive to byte-for-byte changes in `backend/requirements.txt`. An existing container compares its last successfully installed requirements file before deciding whether to reinstall, rather than trusting a stale one-time marker.
