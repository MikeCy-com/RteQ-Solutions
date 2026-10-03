# RTEQ OS — first public release planning pack

> **Historical planning snapshot. Superseded status:** the user subsequently authorized implementation and uploaded V1–V5. All five sources have now been read. See [current implementation status](../IMPLEMENTATION_STATUS.md) and [PDF reconciliation](../PDF_RECONCILIATION.md). References below to missing PDFs/no implementation describe the earlier planning stage, not the current workspace. Legal/provider/release gates remain unapproved.

**Prepared:** 2026-10-03 · **Status:** provisional, planning only · **Release authorization:** NOT GRANTED

**Date provenance:** preparation dates in this pack come from the workspace UTC clock, observed at `2026-10-03T15:18:24Z` and rechecked at `2026-10-03T15:26:06Z`. They are document-preparation timestamps, not approved launch dates or evidence that an account/legal gate has been approved.

No RTEQ application implementation, integration configuration, account provisioning, deployment or runtime validation has been performed. The existing starter application is not RTEQ OS.

## Executive position

- The supplied first-public-release brief is the only available requirements source. The user confirmed that workspace attachments should be checked and that every listed launch gate remains unapproved.
- Attachment retrieval returned no assets. A local workspace scan found no V1–V5 documents or reference images. **V1–V5 reconciliation and visual-reference comparison are pending, not complete.**
- This pack translates the supplied brief into a provisional acceptance baseline. It must not be represented as an exhaustive inventory of the missing versions.
- All modules documented in the brief, plus any additional modules discovered in V1–V5, must be usable and validated before one public launch. Internal stages are not separate public releases.
- The PostgreSQL/Supabase/RLS replacement is explicit in the architecture document, but a clause-by-clause rewrite of V2–V4 cannot be certified until those sources are supplied.

## Documents

1. [Release plan and navigation](01-release-plan.md): users, scope, internal stages, dependencies, bilingual UX and Android scope.
2. [MongoDB, authorization and critical workflows](02-data-security-and-flows.md): SQL replacement, data boundaries, ledger, file delivery, remote access and knowledge AI.
3. [Unified provisional acceptance checklist](03-acceptance-checklist.md): stable requirement IDs, observable pass conditions and required evidence.
4. [Decisions and launch gates](04-decisions-and-launch-gates.md): proposed policies, named owner roles, required approvals, provider validation, recovery and launch evidence.
5. [Project memory](../../memory/PRD.md): original brief, decisions, planning history and prioritized remaining work.

## Source register

| Source | Availability | Treatment |
|---|---|---|
| Supplied “RTEQ OS — first public release” brief | Available in task context | Authoritative current scope; reproduced in PRD |
| User clarification | Available | Check workspace attachments; all listed launch gates unapproved |
| V1 | Missing | No module inventory or precedence inferred |
| V2 | Missing | PostgreSQL/Supabase/RLS prescription known only through the current brief |
| V3 | Missing | Same limitation; no individual clauses verified |
| V4 | Missing | Same limitation; no individual clauses verified |
| V5 | Missing | No claim that it supersedes any unseen requirement |
| Public/admin/customer/dealer style screenshots | Missing | Follow written visual direction only; no invented screenshot content |
| Approved logo, photography and usage licenses | Missing | No substitute assets approved for release |
| Tax/legal advice, provider accounts, hosting inventory | Not supplied or verified | Blocking approval register; never inferred from general documentation |

## Reconciliation procedure when sources arrive

1. Register each original file, version/date, owner and checksum; retain the unmodified source.
2. Extract every requirement, module, workflow, permission, report and integration with a page/section reference. Separate screenshot styling from sample content.
3. Map each requirement to an existing acceptance ID or create a new ID. Record duplicate, compatible extension, conflict, superseded proposal or unresolved decision.
4. Apply the current brief's explicit constraints, including MongoDB and server-side authorization. Do not silently prefer the newest document or silently drop a module.
5. Maintain a conflict log with original wording, proposed resolution, security/financial impact and approver. Mark V2–V4 SQL/RLS clauses “replacement proposed” until the mapped MongoDB clause is approved.
6. Obtain product-owner acceptance of the reconciled inventory. Add test evidence links per ID during later implementation.

## What can be approved next

The product owner can review this provisional plan, supply missing sources and nominate approvers. That does **not** authorize implementation or public release. Implementation requires an explicit later instruction and closure of the Stage 1 entry-to-build decisions in the release plan.

Suggested governance enhancement: use the acceptance IDs as a single release evidence index so financial, privacy and product sign-offs refer to the same requirements.

## Documentation-only verification

- Initial report: [iteration_1.json](../../test_reports/iteration_1.json). This reviewed planning coverage/consistency only and confirmed the six inspected application/dependency files matched their initial SHA256 hashes.
- Initial checklist: 62 acceptance IDs. Added REM-08 for explicitly approved post-expiry asynchronous ticket messaging, bringing the draft to 63. Its business policy is still unsigned; the criterion requires approval and later tests rather than inventing an answer.
- Aligned DEC-07 approvers with ENG/LEGAL/PO. Annotated date provenance after the review raised a differing assumed date; the workspace clock was rechecked rather than inventing a replacement date.
- Missing V1–V5/images remain unresolved source blockers. Source-version/page/conflict traceability must be added once actual files arrive; the current checklist is not certified against those missing sources.
- Runtime/API/browser/provider/security tests were deliberately not executed. The report's runtime “0%” labels mean **not executed**, not measured application failures or readiness results. No launch gate was closed by this review.