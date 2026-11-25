# RteQ File Service — customer-first workflow and industry research
22 November 2026 · Draft UX/engineering specification · PR #36

## Evidence from existing RteQ OS

The system **already** has customer-created `file_orders`, service catalogues, dynamic intake, fitment confirmation, token reservation on final submission, item-bound uploads, quarantined/private assets, technician claim/assignment, work versions, independent MFA-backed quality approval, customer delivery and revisions. Authoritative implementation: `backend/finance_files.py`, `backend/storage.py`, `backend/file_scan_worker.py`, `backend/file_workflow.py`. The frontend runs at `/portal/files` and `/workspace/files`. **Never replace these with a parallel unscoped upload flow.**

## Public workflow research (sources, not claims about RteQ functionality)

1. **Alientech KESS3:** the Slave reads a file, sends it to a paired Master and receives the modified version back for writing. Its Suite provides guided read/write instructions and different OBD/Bench/Boot operations. https://www.alientech-tools.com/en/kess3/
2. **AutoTuner file types:** master files are unencrypted and editable; slave files are encrypted ZIPs for a paired Master; boot backups use the `.bak` extension. Do **not** silently rename or extract uploads. RteQ currently supports direct `.bin`, `.ori`, `.mod` and designated supporting documents, **not** automatic slave ZIP/BAK processing. https://help.autotuner.com/en/articles/2984768-files-formats
3. **EVC WinOLS:** multiple versions per original and plugin-based checksum work are part of a professional modification workflow; retaining the exact original and revision metadata is important. https://www.evc.de/en/product/ols/software/default.asp
4. **Professional file desks:** ask for original read, reading tool/method, vehicle/ECU identifiers, requested operation, and report correction/checksum expectations at delivery. Source describes manual production in WinOLS; RteQ must not imply it possesses a licensed editing engine or automated checksum integration unless actually configured. https://www.reprogramacionesmbv.com/en/trade/file-service/
5. **Automated competitor workflows:** offer original upload → compatibility detection → processing/manual fallback → download. This is a comparative pattern, **not** evidence that RteQ can automatically modify any ECU file. https://www.tuningfileservice.com/en/automatic-files
6. **Connectivity behavior:** MDN warns that `navigator.onLine` is unreliable; use it as a hint only, let the browser attempt the upload, and decide from actual network responses. https://developer.mozilla.org/en-US/docs/Web/API/Navigator/onLine
7. **Feedback and reduced motion:** show byte-level upload progress, then a separate honest state for server scanning and QA; pause CSS animations when `prefers-reduced-motion: reduce`. https://www.nngroup.com/articles/progress-indicators/ and https://www.w3.org/WAI/WCAG22/Techniques/css/C39
8. **Compliance:** EU Regulation (EC) 715/2007 Article 5(2) prohibits defeat devices reducing the effectiveness of emissions controls, subject to narrow exceptions. Service availability/fitment and legal approval must be separately verified; do not promote unsupported emissions-off jobs or auto-release them. https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32007R0715

## Customer page — recommended hierarchy

### /portal/files: welcoming overview
- Header: **File Service** + one prominent **New file request** action.
- A short graphic explaining **Choose service → Vehicle → Original file → Follow progress**. A first-time user should see a guided path, not a dense CRM grid.
- Compact **My orders** cards: order number, vehicle, requested work, understandable state, action **Continue draft / View progress / Download approved file**.
- Use existing server configuration for all labels, spacing, typography and brand accents. No hardcoded secondary theme, and never show internal queue attributes or token administration.

### New request: keep a draft before charging
1. **What do you need?** Show clearly priced, available services as selectable cards; allow multiple service items with transparent token sum, no new financial charge yet.
2. **Which vehicle/control unit?** Reuse saved vehicle and validated fitment selector; collect make/model/year/engine, ECU/TCU identification and read tool/method if known. Put specialist details into **Optional advanced details** with progressive disclosure; don't discard them.
3. **Review and create draft.** Explain explicitly: **saving a draft does not reserve tokens**. On creation navigate to the same order's upload view; do not make an untracked upload from the modal.
4. **Upload original** using the real progress component; initial asset = **quarantined** until malware scan. If an original is required, **Submit order** stays disabled until a clean asset appears. Explain why and provide refresh. Keep fitment/availability and token checks authoritative in the backend.

### Order detail: the memorable visual
- An **ECU/device → signal line → secured cloud** visual shows upload, interrupted connection, and accepted-to-scanning transitions. Offline has a gently separated/broken connection line; do not animate endlessly if reduced motion is requested.
- Show **actual transferred bytes as progress** (XHR, not fabricated timer). At 100% say **Upload complete, now scanning**; never say a file is safe or ready when quarantined.
- Explicit **Retry upload** after an error; it reuses the currently selected in-memory file but creates a distinct version on the original order only after a real server success. Do not silently retry uncertain transactions or store private binaries in localStorage.
- Stages: **Request / Original file / Submit / Approved delivery**. State explicitly when a service does not require an original, when an order was cancelled, or when only some items have been delivered.
- Display original, supporting attachments, working versions and independently reviewed return versions as distinct asset roles. Customers never see unapproved working versions. Each released file keeps immutable ID/version and integrity hash.

## Technician/admin workbench

- **Manager:** see global order queue, fitment exceptions, unassigned work, workload, target times and missing scans; assign a qualified technician, optionally place on hold, escalate and contact customer.
- **Technician:** assigned order only. Download clean original, inspect software/hardware numbers and customer answers, edit using approved tools outside RteQ, upload a `return_file` for the exact service item in the **same order ID**, and submit the scanned version for review. Output v2/v3 is a new asset, not an overwrite.
- **Independent QA:** verified reviewer who did **not** upload or submit the candidate checks file association/version, expected modifications, documented checksum handling and requested lawful scope. Approve or return a reasoned revision checklist. No silent release/claim by the uploader.
- **Customer:** sees only approved output with a clear download action, timestamp and recommended professional writing/verification precautions; can request a revision using the existing reason/quote workflow.
- **Admin override:** only with explicitly granted permissions, MFA, recorded reason/audit and independent review. No new order should be created and no order ownership changed.

## Important blockers, nonfeatures, and future phase

**Implemented in draft PR #36:** persistent nonpublic local original/output storage, the legacy download adapter, real-progress transfer with offline animation and manual retry, role-scoped detail and upload, and a scan-gated customer journey.

**Not automatically supplied by this PR:** malware scanner installation/configuration on VPS; antivirus verdict; WinOLS checksum processing; encrypted KESS3/AutoTuner/FLEX slave interfaces or extraction of ZIP/BAK; guaranteed fitment; legal acceptance of every modification request; real-time messaging delivery; antivirus-backed end-to-end delivery acceptance. These must be independently configured and proven in staging.

**Staging acceptance matrix:** create customer draft; pick eligible service and fitment; upload an exact original; detect offline/failed upload and retry; quarantine then scan clean; submit with tokens; assigned technician downloads and uploads a second `.mod` file to the correct item; scanner clears; technician submits to QA; another MFA-verified user approves; customer can download only the approved result; unauthorized/unassigned/dealer identity denied; tampered checksum blocked; original remains unchanged; scanner unavailable remains quarantined; uploaded assets survive API container recreation; backup/restore, virus rejection and error recovery verified.

Longer-term opportunities: eligible tool-aware archive support with dedicated format/partner validation, drag-and-drop with streaming uploads >20MB, antivirus status notifications, multi-file flash/EEPROM grouping, staged intake with automatic draft save, customer-side audit receipt/checksum, and repair/return-to-stock workflow. These require design/security reviews and should not be advertised as already present.


## Scanner integration: opt-in ClamAV daemon

The new non-public file volume stores both original and modified versions safely, but scan clearance remains mandatory. PR #36 now also supports the official ClamAV `clamd` TCP INSTREAM protocol through an **optional** Compose scanner profile, tested with clean, detected-threat, malformed-response and unavailable-daemon mocks. The scanner runs on a dedicated private RteQ network; signature updater outbound access uses a second dedicated network. Neither scanner port nor private file storage is published to the internet. `MALWARE_SCANNER=clamscan` remains a legacy option.

Official ClamAV resource requirements are at least 3 GiB RAM and preferably 4 GiB for the scanner alone. Check VPS headroom before enabling. Scanner readiness must be a successful PING/PONG, not merely environment-variable presence. Assets remain quarantined if the scanner is missing, unavailable, timed out or returns malformed data. Actual antivirus verdict quality, signature freshness, positive EICAR detection and end-to-end staging remain **unverified** until the deployment is configured and exercised.

Configuration, EICAR acceptance checks and network/resource caveats: [FILE_SCANNING.md](FILE_SCANNING.md).
