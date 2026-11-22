# RteQ OS — File Service customer and technician journey

## Scope: one order, two parties, versioned files

**Source of truth:** existing RteQ `file_orders`, `file_assets`, service-item associations, status history, notes, scan jobs, assignment and quality review. These are **not** replaced by a second booking or ticket system.

**Customer experience** (`/portal/files` → `/portal/files/:id`):
1. Select the desired file service (display pricing in **tokens**, not money), vehicle or saved vehicle, and only the required technical details. Detailed ECU/TCU read-tool information is expandable for experienced workshops.
2. Save the **draft** order; this does not immediately reserve tokens, assign a technician or authorize tuning. The order has a durable ID.
3. Upload the actual original read (`original` input category). The progress bar shows true browser bytes transferred, not artificial countdown. In an interrupted connection, the in-memory file can be explicitly retried while the page remains open. The saved draft remains accessible even if the tab closes.
4. Uploads enter `quarantined`. A configured malware scanner, not upload success, changes the stored asset to `clean`. When a service requires a file, submission is unavailable until at least one clean original exists. The portal polls pending scans and offers manual refresh.
5. Submit the order only after original scan, fitment checks and available **tokens**. Backend transaction reserves tokens. An unconfirmed or unsupported fitment must remain blocked for staff review.
6. On the same order page, see staff questions, status, revisions, approved modified file downloads and the order's history. Never expose unapproved internal versions.

**Technician / administrator experience** (`/workspace/files` → order detail):
1. An administrator or Tuning Manager assigns an authorized technician; qualified technicians may claim eligible unassigned work. Unassigned queue previews must not expose customer identifiers or confidential binaries.
2. Assigned technician opens the **same order ID**, reviews chosen service, original binary and vehicle/ECU details; downloads the original only after malware scan passes.
3. Technician uploads a modified version as `output` tied to the exact `item_id` and category `return_file`. This creates a separate, versioned `file_assets` row and remains quarantined until cleared. It never overwrites the original. An explicitly authorized administrator or super-administrator may perform the same output upload without taking over the assignment only with an MFA-verified session and `file.write`, `tuning.files.work`, and `tuning.orders.manage` permissions; the exception is recorded in the file audit. The uploader can never approve their own uploaded output.
4. Once a clean output exists, technician submits that version to **independent quality review**. A different authorized reviewer approves or returns a numbered checklist. Only a successfully approved output becomes the selected delivery asset. Capturing held service tokens is subject to existing transaction/policy checks.
5. Customer downloads only the approved `delivery_asset_id` from the same order and may request a subsequent revision in that case. Any upload or download is audit logged and rechecks the current authenticated customer/technician scope.

## Special interaction: ECU ↔ cloud connection

Instead of a generic loading spinner, the transfer area visually links an ECU connector to the secure file cloud with animated pulses. An offline state changes the connecting line and icon, explains that the **order draft** is safe, and offers explicit retry whenever the transfer fails. The browser's online/offline status is only advisory and never blocks a user who wants to retry. The selected file is kept in memory only while the tab is open; no unapproved background retries or uploads occur. The experience supports keyboard-accessible file selection, drag-and-drop, `role=alert` validation, a real percentage and `prefers-reduced-motion`. The color tokens and typography inherit system global settings rather than forcing a new palette.

## Private storage and security boundaries

- Dedicated non-public `rteq_private_file_data` Docker volume, mounted **only into the API**, not the public web container. A one-shot nonnetworked root initializer prepares UID 10001 ownership; subsequent API reads/writes run unprivileged.
- `PRIVATE_FILE_STORAGE_ROOT=/var/lib/rteq/private-files` uses random 48-character hex object keys, exclusive file creation, restrictive permissions and validated local paths. API responses never include the storage path. Traversal and symlink reads are rejected.
- The existing external object-storage adapter remains available to read historical file keys. New API environments use the persistent volume. Missing/unhealthy storage is an explicit 503, not a fake successful upload.
- The same private/legacy reader is used by **the quarantine scanner and the authorized download path**. File size, accepted extensions, content signatures for PDFs/images, antivirus quarantine, SHA-256, role restrictions, item binding and independent QA continue to apply.
- **No malware scanner is bundled or activated here.** Release staging must configure a supported scanner, verify known harmless sample inputs reach `clean`, and verify scanner failure keeps assets quarantined. Do not force-clean quarantined files or bypass independent review.
- Back up `rteq_private_file_data` **together with MongoDB**; both are required to restore file assets. Test restoration and container recreation. Never run `docker compose down -v` during upgrades.
- Private volume is protected by filesystem permissions, not application-managed encryption at rest. Use encrypted VPS disks/backups and restricted administrator access for deployment.

## Verified industry patterns (research consulted 22 November 2026)

- [YASTUNING — How file service works](https://yastuning.com/how-it-works/): original read, metadata/notes, custom calibration and result delivery.
- [ECU File Service — dealer intake](https://ecufileservice.co.uk/upload-ecu-file): vehicle, ECU hardware/software, tool, OBD/bench/boot read method, modifications and diagnostic information.
- [Repromatronic — file-service workflow](https://www.repromatronic.com/file-service/): original uploaded and tuned version returned, with case-linked after-sales review and datalog support.
- [ECUTuneFiles — processing and revisions](https://ecutunefiles.com/en/how-file-service-works): order status, file availability and after-sales questions tied to the case.
- [MDN — Using files from web applications](https://developer.mozilla.org/en-US/docs/Web/API/File_API/Using_files_from_web_applications): drag/drop, accessible input and actual progress via XMLHttpRequest, rather than unreliable Fetch upload progress.

The above are external workflow references, **not** assertions that RteQ has those vendors' libraries, tuning algorithms, file decryptors or integrations. RteQ's existing file identifiers and policy remain authoritative.

## Acceptance test / deployment gates

1. **Staging volumes:** both Compose variants pass config validation; unprivileged API can upload private original, restart, download and verify hash. The web/frontend container cannot mount the private volume.
2. **Customer:** create draft, choose saved/manual vehicle, advanced details optional, upload original with stable order ID, see scan in progress, submit only when clean and fully authorized (fitment and tokens).
3. **Technician:** claim/assign, download original, upload output for each item to same order, confirm version increments and cannot leak output to unrelated customer. Test unassigned technician denial.
4. **Reviewer:** scanning absent/failed means no output delivery. Separate reviewer must approve output and existing financial gates remain intact; customer can then download only selected approved output, with audit evidence. Repeat for a revision request on the same case.
5. **Network:** test interrupted upload, offline state, manual retry, timeout, oversize and unsupported extensions; no duplicate submission or phantom completed progress. Test mobile touch and keyboard and reduced motion.
6. **Integration:** this PR is separate from #34 (CMS public-media volume) and #35 (existing-customer invitations); test all three changes together before merging.
7. **Compliance:** request only lawful vehicle software work and obtain appropriate authorization. Do not automatically advertise or implement emissions-system defeat or safety-critical calibration changes.

No real production SMTP, tokens, customer files or tuning binaries have been processed by this draft PR.
