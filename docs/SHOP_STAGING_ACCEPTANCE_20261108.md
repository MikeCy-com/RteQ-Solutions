# RTEQ Shop staging acceptance — category navigation

**State:** Pending real staging verification. Source/CI checks are not a substitute for using the actual Hostinger staging database and image storage.

## Read-only catalogue audit

Run from a machine that can reach the authorised HTTPS staging deployment:

```bash
python3 scripts/shop_staging_smoke.py --base-url https://YOUR-STAGING-HOST --images 20
```

The tool checks the site and API health, the English and Greek Shop paths, live category hierarchy and parent IDs, live category landing API pages and HTML, bilingual product titles, and a bounded sample of real product images. It makes GET requests only and returns a nonzero exit code on failed checks. A pass never authorizes payments or production release. An empty Shop is **not** a successful live-catalogue test.

## Manual verification matrix

| Scenario | Expected |
|---|---|
| English /shop desktop 1440 px | High-contrast mega-menu readable against dark hero; root categories and child columns visible on activation |
| Greek /el/shop desktop 1440 px | All visible navigation and category headings in Greek; category URLs retain /el |
| Tablet 768–1024 px | Menu does not obscure product cards; no horizontal document overflow |
| Mobile 360–430 px | Root categories scroll horizontally inside menu, not the page; panel and child links remain tappable (44 px target) |
| Touchscreen | Click/tap expands menu; second tap collapses; child links open their category pages |
| Keyboard | Tab moves through root buttons and links; Enter/Space opens; Escape closes panel; focus remains usable |
| Parent category landing | Breadcrumb, description, image and subcategories match saved backend data |
| Leaf category landing | Correct products, no subcategory grid; /el title and SEO match Greek content |
| Compare product list | Category filter affects real products; brand filter remains compatible |
| Category reorder admin | Drag between siblings persists; up/down keyboard buttons also persist; cross-parent drag is rejected |
| Product image | Authenticated staff can upload JPEG/PNG/WebP; gallery order and main image match public product after publication |
| SEO / search engines | /shop/category/:slug has canonical, EN/EL hreflang, category description, and sitemap entry |
| Anonymous permissions | No media upload or category editing without authorized staff permissions |

**Important:** Existing product edits must pass the RTEQ draft/publish workflow. A changed category parent/order is a live navigation configuration change and should be staged and checked before production use.

## Known external blocker

The documentation lists the previous Hostinger staging hostname as `srv2094642.hstgr.cloud`, but an external read of its health endpoint and Shop was not possible in this conversation. Do not mark the real data, SSL, image storage, phone/tablet or live navigation checks passed until this is reachable and inspected with a real environment.
