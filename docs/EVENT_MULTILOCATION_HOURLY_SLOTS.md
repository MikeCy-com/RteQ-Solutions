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
