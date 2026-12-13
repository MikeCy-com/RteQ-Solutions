# RteQ account and operations audit

This review covers GitHub code, synthetic browser sessions and isolated test databases. Production data and provider deliveries are outside its scope.

## Where to find the changes

| Area | How to use it | Controls |
| --- | --- | --- |
| Customer 360 → Accounting | Review outstanding balances, then set or remove a credit limit in the selected currency. | Finance permissions and a revision check protect edits. Limits are for monitoring. Existing checkout and customer pricing rules still apply. |
| Shop → Inventory | Open a low stock or out of stock alert. | The operations monitor uses all locations, checks every ten minutes and resolves the incident after recovery. |
| Portal → My devices and licences | Choose the account, review expiring licences and request a quote. | An estimate needs a positive configured price. Staff confirm the quotation. There is no automatic charge or renewal. |
| Portal → My devices and licences → Downloads and recent activity | View up to 50 recent events, clean shared documents and approved vendor pages. | Access is checked separately for documents, orders and licences. A Super Admin can set a public HTTPS page on a verified paid order in Shop → Orders. Refunds remove it from this list. Never put keys or private tokens in a URL. |
| Portal → My devices and licences → Register a device | Enter a serial or scan a serial QR from a photo where the browser supports it. | The request goes to staff. Check ownership and any brand and serial match before saving the device in Customer 360. Registration grants no licence. |
| Communications → Live chat | Review flagged answers and continue the same conversation. | Signed-in customer feedback and authorised staff accuracy ratings are separate. A rating cannot publish knowledge. Use the existing resolution review queue and second reviewer before enabling approved answers. |
| Super Admin dashboard → Business and quality checks → Run checks | Inspect the last 30 days of answer reviews and staff activity, current catalogue gaps, possible duplicates and query timings. | Requires MFA and the relevant permissions. Follow the links to inspect examples. Unavailable sections require investigation. No records are merged automatically. |

## Repeatable checks

- The backend suite checks English and Greek label pairs, default navigation, bundled brand and category images, static SEO paths, sitemap links and canonical URLs. Production CMS overrides and external pages require a separate review.
- Disposable database tests cover account isolation, stale revisions, paid and refunded access, balance calculations, repeated chats, registration review, duplicate examples and stock alert recovery.
- Chrome exercises the built portal with test responses and external traffic blocked. It checks mobile launch and routing, device support, account changes, downloads and links from the quality report. Browser fixtures and backend integration tests run separately.
- Check the GitHub Actions results for the exact release commit, including restricted MongoDB access, the backup and rollback drill, security checks and the web build.

## Checks reserved for a separately approved release

1. Verify the target backup and restore plan, scheduler settings, role grants and provider configuration before switching traffic.
2. With authorised test accounts, inspect live catalogue and duplicate candidates. Verify the supplier destination for each approved download. Check translated CMS content, actual images and external links.
3. On supported phones, check QR scanning, push opt-in, delivery and opening an alert. Test the fallback on a phone without QR support. Confirm email and payment provider behavior with authorised test transactions.
4. Confirm the running revision and check health, queues, customer login, support and staff access after rollout. Use the release rollback procedure if verification fails.
