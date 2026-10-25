# RTEQ website expansion — CMS, SEO and controlled workflows

Updated 2026-10-22, workspace local date. This is an internal development milestone, **not** completion of all V1–V5 release gates.

## User decisions for this milestone

- Match the supplied full-page frontend reference, with dedicated Shop and public Knowledge Base navigation. Reference: `viber_image_2026-09-27_18-06-04-471.png` (artifact `p5tcxbre`).
- Select Stripe now through an extensible provider interface; permit switching to other providers **after their adapters have been implemented and verified**. Never suggest that an arbitrary provider name works without integration.
- Build real remote-request/consent/technician authorization, but keep actual TeamViewer connections blocked until the provider/account/device controls are verified. No simulated connection states.
- Use verified existing content publicly; new catalogue entries, prices and articles require review. Do not invent official distributorships, partnership contracts, certifications, training dates, stock levels or prices.

## Reference-matched public experience

Implemented compact black sidebar: Home, Products, Services, Support, Training, Knowledge Base, Partners, About, Contact; separate RTEQ Portal and **Shop** buttons, search and EN/EL language routing. The full-width workshop hero, featured technology band, brand tiles, services grid, ecosystem cards, training, knowledge previews, technology-brand strip and multi-column newsletter footer follow the reference's order and dark/light composition.

Photographs of workshop/technician/training are **illustrative generated assets**, not claims about an actual RTEQ facility, employee or completed course. TOPDON device images are from its official product page; the existing RTEQ logo is retained. Formal publication/image-rights approvals remain in the release register.

Initial public knowledge comprises the three existing RTEQ service summaries, with source links. New technical tutorials are not invented. The TOPDON Phoenix Smart product has been entered as a **draft**, sourced from the manufacturer, with no invented price/stock. It will not appear publicly until reviewed and published. Training supports real enquiries; no unapproved schedule or certification is advertised.

## CMS controls now available

`/workspace/cms` provides:

- **Homepage layout:** edit bilingual text, images/alt text, CTA labels/paths, section visibility and order; add/remove reusable text sections. Edit existing solution/feature/ecosystem lists and card content.
- **Brand and site content:** logo/accent, legacy public-page copy, contact details, footer columns, legal links and social URLs.
- **Contact page:** add, remove and reorder up to 50 bilingual contact details. Phone, email, address, link and custom information cards can have their own labels, values and notes; global contact settings remain the fallback when no custom cards are configured.
- **Navigation:** create, rename, remove, reorder and hide public links; reorder/hide staff/portal links while the backend rejects protected-path or permission changes. Public navigation never grants authorization.
- **Content:** pages, training, events, blog posts/categories, brands and knowledge categories each keep their own CMS area and records. Their bilingual title/description/body, clean slug, image/alt, category/tags, source URL, ordering and SEO fields are editable. The shared block builder adds ordered text, accessible images, feature grids, calls to action, and FAQ groups to each record; product records use the same blocks in the Shop product editor. Blocks are bounded and checked for safe links and required English/Greek copy before publication.
- **Training drafts:** startup imports three editable bilingual programme outlines in the dedicated Training area. They remain unpublished and carry no schedule, price, availability or certification promise until the owner reviews and updates them.
- **Standalone landing pages:** Events, Training and Partner Centres tabs also edit each standalone route title, introduction and structured content blocks through the shared site review workflow. Event records and partner locations remain managed in their own tools. Historical event entries are imported as bilingual, completed drafts for staff review; only untouched imports may be refreshed, and previous-brand wording is excluded.
- **Website Pages boundary:** this section controls static application routes and custom CMS pages. Service Categories, Events, Training and Partner Centres are managed in their dedicated CMS sections and are not duplicated in Website Pages.
- **Service categories:** a dedicated Service Categories area edits vehicle category names, summaries, support points, images, icons, visibility and display order. It uses the audited site draft/review workflow. The category ID sets its `/services/{id}` route; existing route IDs should be kept stable. Events, Training and Partner Centres remain in their own standalone CMS areas.
- **Blog:** bilingual post and category drafts use the same audited review, publication snapshot, revision history and restore workflow. Published categories filter their posts; stable `/blog/{slug}` and `/blog/category/{slug}` pages have public navigation, localized category filters, sitemap entries and server-rendered SEO metadata. A post may be uncategorized; if assigned a category, that category must exist, and it must be published before the post can be published.
- **Media:** image upload, safe decode/re-encode to WebP, dimensions, name/alt metadata, copy URL and archive. Private customer files use a separate authorized path and remain quarantined without scanning.
- **Translations:** editable English/Greek interface labels.
- **SEO:** global title suffix/description/social image, index switch and per-static-page title/description/noindex; redirect manager and actual sitemap/robots links.
- **Review/history:** save draft, submit, review/publish, withdraw; publication snapshots and revision history/restore. Restoring old content produces a draft rather than silently changing public content.

### Editorial invariants

1. Saving content or site settings does **not** publish it.
2. Public APIs/HTML read only the approved publication snapshot; a newer draft never leaks into the live article/product.
3. Explicit `cms.publish` is required after submission. Marketing has edit permission but cannot publish or use old APIs to bypass review.
4. Reviewer reason/actor/time are audited. Revision checks reject conflicting edits. Publication with images requires bilingual alt text, and bilingual titles/content are required.
5. Protected staff/customer routes, permissions and financial/remote gates cannot be changed using CMS content.
6. Legacy `/cms/config`, `/cms/pages`, `/cms/products` mutation routes deliberately return `410 EDITORIAL_WORKFLOW_REQUIRED`; reviewed `/cms/site` and `/cms/entries/{kind}` replace them. Existing public legacy endpoints return published snapshots only.

This does not make arbitrary application code, security checks or every possible future page layout editable. Available section types and business operations remain typed server/application features. Campaign scheduling and remaining business-configuration modules are separate release work.

## SEO requirements traced to the PDFs

| Source | Requirement | Implemented behavior |
|---|---|---|
| V1 §10 pp12–13, SEO-001 | Human-readable stable URLs, not query-string-only canonical pages | Type-based slugs and locale paths below; server validation |
| V1 §10 p13, SEO-002 | Redirect old canonical path when slug changes | Actual HTTP 301 generated **after reviewed publication**, for EN and EL; draft-only slug edits do not move public URLs |
| V1 §10 pp12–13 | Meta title/description, canonical, Open Graph, structured data | Generated from the published record and CMS configuration in initial HTTP HTML plus client route updates |
| V1 §10 and V2 §11 p8 | Sitemap, robots, image alt, previews/noindex | Actual `/sitemap.xml`, `/robots.txt`, bilingual alt; drafts/private routes excluded; authenticated local draft preview |
| V2 §11 p8 | Public rendering and canonical URL per type/locale/slug | FastAPI metadata/published-content resolution + shared Node HTML middleware for browser and crawler alike, not bot-only rendering |
| V3 §12 p11 | Content slugs, SEO and redirect storage | Existing collections + publication snapshots/SEO fields/redirect records; Mongo indexes enforce published slug uniqueness per collection |
| V5 §12 p7 | Editor SEO panel, category fields, redirect manager | Dedicated SEO tab/search snippet, category editor, manual301/302 and redirect hit counts |

### Canonical route convention

English uses unprefixed public routes. Greek uses `/el`. `/en` aliases redirect to unprefixed English. Trailing slash variants redirect to their stable non-trailing canonical path.

| Content | English | Greek |
|---|---|---|
| Home | `/` | `/el` |
| Catalogue / shop | `/products`, `/shop` | `/el/products`, `/el/shop` |
| Product detail | `/products/{slug}` | `/el/products/{slug}` |
| Public knowledge | `/knowledge` | `/el/knowledge` |
| Article detail | `/knowledge/{slug}` | `/el/knowledge/{slug}` |
| Knowledge category | `/knowledge/category/{slug}` | `/el/knowledge/category/{slug}` |
| Blog | `/blog` | `/el/blog` |
| Blog post | `/blog/{slug}` | `/el/blog/{slug}` |
| Blog category | `/blog/category/{slug}` | `/el/blog/category/{slug}` |
| Training | `/training`, `/training/{slug}` | `/el/training`, `/el/training/{slug}` |
| Technology brand | `/brands/{slug}` | `/el/brands/{slug}` |
| Custom CMS page | `/pages/{slug}` | `/el/pages/{slug}` |

Search/filter query parameters do not create query-string-only content canonicals. Search/cart are noindex. Unsupported routes return real **404**, not a success response redirected to Home. Redirects must stay on-site; loops, overlong chains and core/protected route hijacking are rejected.

`/sitemap.xml` includes published, indexable content only (and approved static routes); EN/EL alternates are present. Draft/withdrawn/noindex records, staff/customer routes and private file IDs are not listed. Global indexing remains OFF in this internal preview: `robots.txt` disallows crawling and HTML says noindex until the owner explicitly approves indexing through CMS review. That is intentional, not a broken sitemap.

### Serving requirements

`frontend/seo-middleware.cjs` is shared by the running CRA development host and `frontend/website-server.cjs`, the supplied production static host for the intended external environment. It resolves metadata from FastAPI, injects canonical/hreflang/OG/JSON-LD and meaningful escaped public content before JavaScript runs, and handles HTTP301/302/404/sitemap/robots. React subsequently renders the same published data.

The intended Hostinger setup must use this Node host (with `NODE_ENV=production`, required `PORT` and the configured backend URL), or an equivalent upstream arrangement forwarding the same public SEO routes. Serving `build/index.html` as an unconditional SPA fallback would **lose actual HTTP SEO/redirect/status behavior** and is not accepted. Production configuration itself has not been executed or certified here.

Per-response CSP nonces are sent in the **HTTP header**, including to the preview edge security challenge; no broad `unsafe-inline` script allowance was added. Development-only instrumentation is opt-in because it previously injected invalid option children and scripts without nonces. Production nonce policy omits `unsafe-eval`.

## Payments and switching providers

- A real **Cyprus Stripe test sandbox** was provisioned through the supported integration path; keys and webhook secret remain server-side. Owner claim URL is available only to authorized administrators in `/workspace/payments` and through the provider's account email.
- Current catalogue checkout is one-off **physical tools**. Server reads a reviewed publication's price in integer minor units; client supplies only product IDs/quantities. Enquiry-only/unpublished items cannot be purchased.
- Cart, server quote, pending checkout identity/idempotency, Stripe hosted-checkout adapter, signature validation, authoritative provider lookup, minimal payment status and refund/dispute-event recording are implemented. `complete` without `paid` never settles an order. Price/currency/customer/environment must match the original order.
- Stripe **tax calculation only** is selected. Its tax configuration is pending the verified business address, so checkout remains disabled. No fictitious legal address or silent switch to processing-only was used. An explicit owner-acknowledged DIY tax mode is available, but it is not legal/tax approval and does not remove live release gates.
- The active provider is a server setting. `Gateway` defines checkout, retrieve, verified event and environment contracts; registered adapters appear in the admin selector. Unknown/unimplemented providers are rejected, not displayed as working. Existing orders preserve the original provider for reconciliation after a future switch.
- Live credential mode is checked against configured mode before checkout; a live key cannot silently act as a test key and bypass live approval checks.

**Not tested as complete:** an actual successful card charge, fulfilment/shipping/tax-invoice flow, card-funded token package purchase or full monetary refund operation. No successful charge is claimed while tax/account gates remain incomplete. Stripe Tax does not replace the Cyprus adviser's invoice/VIES/token policy sign-off.

## Controlled file and remote workflows

### File orders

UI/API now expose draft submission/cancel, technician claim, output upload, per-item delivery and token-refund request/review. Fulfilment requires the assigned technician and a clean same-order output; capture clears reservation and records matching release/debit entries. Cancellation releases only unfulfilled reservations; refunds cannot exceed captured-minus-refunded tokens and require a different authorized Finance approver, MFA and a compensating entry. A delivered output is downloadable only if linked to a fulfilled item. Draft cancel uses a conditional write to avoid false success during a submit race.

**Financial execution remains blocked:** the current MongoDB instance is standalone, approved tax/wallet/lawful-catalogue policies are absent, and a malware scanner is not configured. The protected multi-document commands are implemented but capture/delivery/refund execution has not passed a real transaction-capable environment. Do not describe this as a completed token→delivery/refund acceptance test.

### Remote requests

Eligible ticket + own device → request awaiting consent → explicit customer consent → ready → assigned technician → MFA-authorized five-minute request → provider-start verification. Customer can revoke; wrong customer/device and unverified unattended enrollment are denied. Actual start returns `REMOTE_NOT_CONFIGURED`, as explicitly requested, rather than claiming to connect. Expired entitlement blocks new authorization/start; provider-confirmed in-progress-session expiry semantics remain part of the future provider integration.

## Verified outcomes

- `test_reports/iteration_4.json`: testing agent independently confirmed Shop and public Knowledge are discoverable on desktop/mobile EN/EL; six backend tests passed. It found preview option-markup/CSP issues.
- `test_reports/iteration_5.json`: after fixes, **13/13** backend checks passed (7 new + 6 rerun). Real authenticated CMS UI draft→review→publish→public verification→restore passed. Tested article revision isolation, marketing publish denial, real301/302, canonical/hreflang/JSON-LD, noindex sitemap filtering, image re-encoding/SVG rejection, own-device and consent lifecycle.
- TypeScript and optimized build pass. Testing reported no remaining functional/hydration/CSP defect; intermittent Cloudflare/in-flight `ERR_ABORTED` during rapid navigation had no reproduced application failure.
- No providers or successful connection/payment flows were simulated. Temporary QA identities/content were cleaned without altering the source-import product draft or genuine source content. Audit and revision evidence remain.
- Final cleanup verification caught a QA hero title, page-noindex override and exact test identities/redirects left by earlier cleanup. The verified pre-test publication was restored with a new revision/audit event; broad cleanup code was removed and fixtures hardened. **Testing-agent iteration6 then passed 12/12 read-only checks**: original hero restored, Shop/Knowledge EN/EL/mobile work, no QA users/redirects/public test content, the real TOPDON draft remains private, global indexing stays off. Earlier13/13 are workflow checks; these additional12 are final-state checks, not a claim of whole-release acceptance.

## Remaining pre-launch work

Verified tax/legal/account setup, replica-set transactions and malware scanning; real charge/settlement and full token funding/invoice/credit-note reconciliation; TeamViewer provider lifecycle/enrollment/termination; native Android, email/mailboxes/push/outbox execution, AI/RAG and leak tests; advanced dealer/contact/role management, license lifecycle, remaining reports and scheduled publishing; full restore/monitoring/incident/accessibility/security acceptance and all original launch gates. These remain before one public launch—not silent post-launch deferrals.
