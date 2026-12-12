# Vehicle catalogue and workshop review

These are changes on a GitHub review branch. No production data was inspected or modified. A catalogue label is a search suggestion. Only a separate, reviewed fitment record can establish service availability.

## Staff guide

1. Open **File Services → Vehicle database** at `/workspace/files/vehicles`. Select **Makes**, filter by vehicle type and search for the manufacturer. Open **Models** beside a make to browse its children or use **＋ Model** to add one. Staff need catalogue read access to browse and catalogue write access to change data.
2. Select the applicable types for each model, especially on makes covering different categories. Use **＋ Variant** for a specific generation, market, engine and production range. Leave unknown facts blank. Check **Catalogue completeness** for gaps.
3. Choose **Import catalogue JSON or CSV** for variant batches. Paste or select UTF-8 data with a header, at most 500 records and 1 MB. The expanded JSON must also fit the size limit. Quote fields containing commas. Use the existing catalogue slugs for established records. Review the preview and commit within 20 minutes. The preview cannot commit if a row has errors.
4. Verify variants, control units and service rules separately. Imported variants start in **Needs review**. Use documented sources, confidence and dates. Never infer engine coverage, compatibility, a support licence or a final price from the make and model.

Minimum CSV header

```csv
vehicle_type,make,model,variant
```

Optional columns include `make_slug`, `model_slug`, `generation`, `model_year_start`, `model_year_end`, `production_year_start`, `production_year_end`, `engine_code`, `fuel_type`, `power_kw`, `transmission`, `market`, `displacement_cc`, `cylinders`, `body_style`, `drivetrain`, `source_reference` and `verified_on`. Supply the last pair together with a date in YYYY-MM-DD format or omit both. Import accepts no CSV approval column.

## Directory scope

A clean database starts with 96 distinct makes and 520 model family labels. Makes can appear under several types. Existing, custom, inactive, archived, renamed or conflicting records can change installed totals. Check local spelling, market, generation and category before treating any label as authoritative. This is a curated starting list without external manufacturer verification.

| Type | Makes | Model families |
| --- | ---: | ---: |
| car | 43 | 232 |
| motorcycle | 9 | 26 |
| van | 14 | 39 |
| truck | 27 | 95 |
| bus | 13 | 38 |
| atv | 4 | 7 |
| agricultural | 8 | 29 |
| construction | 9 | 26 |
| industrial | 4 | 12 |
| marine | 4 | 16 |

Truck coverage includes pickups and heavy trucks. Renault Trucks and Ford Trucks have separate entries. Review any older mixed records and unclassified models on multi-type makes. The directory does not decode VINs. A separate [manufacturer reference list](../frontend/src/manufacturer-references.json) provides engine codes or families for selected models. Check the market, year and exact vehicle before using a code. See [coverage and rollout](RELEASE_AND_CUSTOMER_FEATURES.md).

## Customer and staff workflows

- **My Garage → Jobs & service history** at `/portal/vehicles` lists recent job cards, support requests and file orders according to account access. Select **Add job** to record work, mileage, status, due date, technician and branch. Use the branch, status and due date filters to search open jobs. The overview shows 30 at a time, with dated work first. Due today and overdue follow the Cyprus calendar. Use Previous and Next for the remaining jobs. Branch and technician are labels visible to the workshop, not separate access groups. Read-only contacts cannot write job cards. Confirm permissions before entering customer data.
- **Tools → Request renewal** at `/portal/tools` opens an editable sales enquiry. The reminder covers selectable 7, 30, 60 and 90 day periods and includes recently expired records. The customer decides whether to submit. A request does not activate a licence, take payment or send a marketing campaign.
- **Inventory → Stock status → Restock review** shows low or unavailable tracked items at a location. Gross units count checkout captures and point-of-sale sales in the preceding 30 days. Reservations reduce available units. Suggested replenishment equals the higher of 14 days of gross sales rounded up or the warning threshold plus one, minus available stock, with a minimum of zero. Check returns, seasonal demand, other locations and pending deliveries manually. No purchase orders are created.
- **AI settings → Assistant performance** shows 30-day usage and separates requests for a person from unanswered questions. Review suggested subjects and refresh articles in **Knowledge**. The optional 180-day approval limit applies to website chat. Aggregate results do not publish conversations or train a model automatically.

## Super Admin storage checks

Open **Dashboard → Storage readiness → Run checks** after signing in with MFA. The check is read-only and shows the time it ran. In restricted mode it checks the runtime account's explicit collection grants and indexes. Otherwise it checks indexes only. The check does not create roles, change privileges, write test data or approve a release.

- **Review database permissions** means that access is incomplete. Include all three feature collections in the reviewed inventory during staging. Do not assign broader database roles.
- **Check database indexes** means the expected indexes are missing or unsuitable. Inspect the unique workshop job ID, the history and due-date indexes and both draft and cart expiry indexes.
- If access was restored after startup, repeat application startup in an approved maintenance window. A verification failure or timeout is an unknown state.
- The restricted role fixture exercises job edits, draft expiry index creation, recovery deletion and audit protections in an isolated database. It cannot prove live role configuration.

## Browser and performance checks

The GitHub frontend job launches the compiled application in Chrome with an isolated, synthetic API at 1440 and 390 CSS pixels. It rejects unexpected writes and checks support eligibility changes, workshop filters, vehicle selection, renewal enquiries, catalogue parent selection and the import dialog. No live sessions or backend credentials are needed. Initial compressed entry assets have regression limits of 270,000 bytes for JavaScript and 70,000 for CSS. These limits are based on the current split build with headroom. They exclude later route downloads.

## Checks before any future release

- Use an isolated staging copy. Review the restricted database collection inventory for `workshop_jobs`, `editor_recovery` and `shop_saved_carts`, including job indexes and the seven-day draft and 30-day cart expiry policies. Follow [restricted database role guidance](RESTRICTED_DATABASE_ROLE_20261125.md). Do not broaden audit privileges.
- Initialize twice. Check for duplicate labels and preserved staff edits. Verify a multi-type make, archived records, 50-row pagination and a category mismatch. Test valid and malformed imports, duplicate rows and rejected stale previews.
- With separate test accounts check view-only, write, disabled portal and cross-customer access. Confirm the selected vehicle reaches the support or file request and a missing or expired device licence blocks technical support. Change the selected vehicle and check that stale control units disappear.
- Compare inventory suggestions against stock movements for two locations. Check the quote form without sending. Confirm that a human handoff remains available and stale knowledge is excluded when the policy is enabled.
- Profile cold loads and navigations on mobile and desktop, including slow connections. Compare built assets separately from live loading times. Review slow queries against a representative database. The review branch uses lazy page loading, paginated staff browsing, on-demand counts, batched device lookups and a single compatibility request for up to 20 services and 20 units.
- Run the full GitHub workflows. Resolve all release gate failures before any rollout. Follow [the release checklist](HOSTINGER_DEPLOYMENT.md). No deployment is part of this review.
