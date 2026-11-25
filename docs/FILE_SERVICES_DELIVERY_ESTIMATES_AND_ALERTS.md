# RTEQ File Services — customer progress, staff action alerts and ETA policy

**Status:** PR #39 staging implementation. No production release, no automatic delivery.

## Customer experience (provider-neutral)

All customer-facing stages are RTEQ-owned:
1. Original file upload / request received.
2. File received by technician (only after a technician is assigned).
3. File processing: display the names of active requested services.
4. Final quality review.
5. File ready after existing scanned, independent MFA-reviewed release.

Customers **never** see WinOLS, search failures, source-library project IDs,
matching percentages, source-agent status, technician notes or an internal
`sla_due_at` configured service target. The portal uses
`customer_progress.delivery` from the server, not the client or the internal SLA.

The text is a carefully qualified *estimated delivery window*, not a
guaranteed deadline. If the evidence is sparse, the order is on hold,
a search failed, a technician has not been assigned, the backlog cannot
be determined, the computed window is too near, or an estimate is overdue,
display **Delivery time is being confirmed** / **Our team is reviewing timing**.

## Conservative historical estimator

- Only **actually fulfilled service items** with valid submission and
  completion timestamps within the last 365 days are sampled.
- The first preference is the assigned technician's comparable completed
  service history (at least eight samples), then comparable service history
  (at least sixteen samples). With fewer samples, show no time.
- Estimate from the observed 90th-percentile elapsed completion duration,
  with 35% contingency and 12 hours for QA, and a general minimum of
  36 hours from original submission.
- Count *older unfinished jobs actually assigned to this technician* and
  add a conservative 12-hour queue buffer per preceding job. If the queue
  cannot be determined or exceeds 20 jobs, withhold an estimate for staff review.
- Do not claim a predicted deadline when it has passed or would leave fewer
  than 12 hours from the present. No rolling minute-by-minute shortened
  deadline is invented.
- Multiple unfinished services add their duration rather than assuming
  parallel completion.

A verified file match *may* shorten the estimate only after staff explicitly
verify hardware, software, file layout, checksum, rights and vehicle fitment,
**and** enough actually delivered historical matched jobs exist (eight
technician or twelve service samples). A similarity score alone has zero
effect on the deadline. A faster path still has an independent QA buffer,
a minimum elapsed duration and a remaining-time sanity check.

An unresolved no-match or agent failure suppresses the old potentially
optimistic estimate. Once staff resolves the alert, historical **manual
completion** durations (not the faster automated path) can be used if the
sample count is sufficient; otherwise the ETA remains unconfirmed.

The current heuristic is not a statistically validated service-level
guarantee. Backtest real customer delivery against estimated windows before
advertising expected accuracy, and tune constants only from empirical
performance, not arbitrary marketing targets.

## Staff alerts: no match and technical failure

- The search result persists `action_required=true`, `action_status=open`
  for `no_match` or `failed` (including exhausted agent retries).
- The File Services dashboard and technical order page display a prominent
  alert, order link, manual next action, note field and **Acknowledge** /
  **Mark resolved** actions. Actions require a meaningful reason and are audited.
- Existing role-scoped staff bell notifications are sent to RTEQ admin/tuning
  managers and the **assigned technician**. Their source IDs are deterministic
  per search attempt; retries can create a new alert without duplicating
  the same attempt. The alert page retries bell delivery after an outage.
- Staff alert queries are customer/assignment scoped; customers cannot call
  this API and cannot see the internal search status.
- Resolving an alert means staff handled the manual exception; it does **not**
  certify compatibility, release a file, debit a wallet or mark customer
  delivery completed.
- If the alert feed fails to load, the staff UI says the alert status is
  **unverified**, rather than silently showing no alerts.

## Release acceptance

1. Complete GitHub CI, frontend build/tests, and Python security/ETA tests.
2. Test no-match, retries, expired agent leases, API outage and a high-volume
   queue with staff roles (manager, assigned/unassigned technician, customer).
3. Verify notifications only reach authorized recipients, survive temporary
   notification outages and never leak external-provider identity to customers.
4. Backtest estimate coverage on representative real order history before
   enabling delivery windows. Prove that slow tail and queue size produce
   cautious estimates and that sparse/overdue cases are withheld.
5. Confirm the independent file scan, technician ownership, token ledger,
   independent MFA QA and final customer download remain unchanged.
6. Combine PR #39 with related #36/#37 changes and run Hostinger staging
   smoke. Confirm EVC licensing before enabling the separate Windows WinOLS
   worker. **Keep automatic output file return disabled.**
