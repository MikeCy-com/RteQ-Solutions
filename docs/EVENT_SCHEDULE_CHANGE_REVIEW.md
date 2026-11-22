# Event schedule changes: staff contact and monitoring

When an already published event's session location, start/end time, or availability changes, the CMS publication workflow compares each **real active registration** with its originally selected session snapshot. Any affected booking is marked `contact_required` (with a reason, timestamp and deterministic schedule fingerprint). A second publication of the same configuration does not duplicate the task.

- No customer details or appointment times are fabricated, and no automated rescheduling email is sent.
- Pending event email jobs are moved to `needs_review`; the delivery worker independently blocks notices with `contact_required` or a mismatched published session.
- In **Website CMS → Events → Registrations**, staff can see the original selected time and the latest published time. Staff must contact the person and **Record completed contact**, specifying phone/email/in-person/other and a written note; the action creates an auditable CRM activity.
- Marking contact complete does **not** silently accept a new time on the registrant's behalf and does not requeue or resend an old confirmation. If a new schedule is published, a new schedule fingerprint triggers fresh staff review.
- The internal operations monitor checks outstanding event contacts and event email jobs in `needs_review`, notifying administrators with aggregate counts, not contact data. Review these alerts via event CMS and Marketing → Automations.

**Operational limitations:** A staff-confirmed appointment change / registrant acceptance should be supported by a future dedicated action with capacity checks, explicit audit, new session snapshot, and fresh consent-safe confirmation. Today's workflow intentionally favors manual contact and suppression to prevent false booking confirmations. The publication reconciliation is best-effort; any failed reconciliation logs an error and requires staff review. Further staging acceptance should verify the entire editor→publish→registrations→staff-contact journey with authorized test records and an explicitly disabled outbound SMTP flag. No live rollout is authorized by CI alone.
