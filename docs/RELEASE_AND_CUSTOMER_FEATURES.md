# Vehicle references, shopping and support

These changes are under review. The examples below are for test accounts in an isolated environment. The production release remains blocked until the published MongoDB image passes the release check.

## Find a vehicle

Open **File Services → Vehicle database**. In the model list, search by a model name or an engine reference such as D2676. Follow the manufacturer and engine links for the original specifications. Photos or renders and logos load directly from manufacturer sites. A browser will contact those sites when loading the images. Failed images are hidden. Review usage rights and availability in the intended markets before release.

The [reference list](../frontend/src/manufacturer-references.json) covers 20 exact make and model names with 18 images, two make logos and 22 engine references across 14 models. Empty fields mean the corresponding evidence was unavailable. The list includes both specific engine codes and broader families. For example, compare the [Toyota Corolla UK specification](https://media.toyota.co.uk/wp-content/uploads/sites/5/2021/03/1614591100210127MCorollaTechSpec.pdf#page=1) with the [MAN TGX equipment range](https://www.man.eu/global/en/truck/all-models/the-man-tgx/equipment/tgx-equipment.html). A family reference cannot establish fitment, service instructions or the engine installed in an individual vehicle. Check the year, market, variant and vehicle records first. Nothing here overwrites workshop records or authorizes a service.

## Set up the shop

- In **Products**, edit an accessory, bundle or licence and select **Compatible tools**. Choose actual catalogue products. For a bundle also configure the component products. Review and publish through the ordinary product workflow. Bundles remain enquiry-only pending staff confirmation of stock, fulfilment and licensing.
- Customers see compatible items on product pages and in **Tools** for active registered devices linked by catalogue ID. Device suggestions use up to 200 tools and display up to 12 results. There is no serial-number matching or inferred compatibility. A recommendation confers no licence or support entitlement.
- In **Pricing**, use **New wholesale price**. Select the dealer tier, product, minimum quantity, price, currency and dates. The shortcut starts at two units. Use the existing approval process. Preview a member and a non-member above and below the threshold and check customer-specific rules. A general quantity rule applies to everyone.
- Signed-in shoppers can resume their cart across devices. A return after 30 minutes can show **Resume your cart**. **Later** hides the reminder. No email campaign runs. Items expire after 30 days without a save. Prices are recalculated. Matching pending and paid orders are suppressed to reduce duplicate checkouts. If two devices change the same version, review unsaved changes before reloading. Anonymous carts remain browser-specific.

## Review a resolution

1. On a resolved or closed support ticket, select **Propose resolution for Knowledge**. This is available to authorized staff on eligible new customer-facing staff replies. Historic messages without verified staff provenance and private notes are excluded.
2. Select a reply and write a general answer in your own words. Remove names, contact details, account data, identifiers and technical procedures. Confirm redaction. The system saves a draft without copying the conversation.
3. In **Knowledge**, a separate authorized reviewer checks the content, audience and translations. The author and latest editor cannot approve their own resolution. Approval permits indexing. Website publication requires a separate decision.
4. In **AI settings**, a Super Admin using MFA can enable **Use separately reviewed support resolutions in assistant answers**. It starts off. To stop using a specific approved article, withdraw approval. To stop all resolution use in answers, disable the switch. Prior conversations are unchanged.

The assistant retrieves reviewed articles at answer time. It does not retrain itself on private chats. Verify indexing is running before testing a new article. Test with separate signed-in and anonymous sessions. A website visitor needs a separately published article. Specialist work and requests for people stay with staff.

The other three switches start on. Suggested ticket topics help staff triage without changing the customer's category, priority, assignment or cover. The language selector supplements English and Greek with guided help in Bulgarian, French, German, Italian and Spanish for hours, location and renewal requests. Other questions can go to staff. Disabling device suggestions leaves the public shop's compatibility links in place.

## Release decision

1. Review the [database role inventory](RESTRICTED_DATABASE_ROLE_20261125.md) for `shop_saved_carts`, `editor_recovery` and `workshop_jobs`. Confirm the cart and draft expiry indexes and the workshop history, due-date and unique ID indexes. Check **Dashboard → Storage readiness** under the actual restricted account in staging.
2. After independent review of the runtime changes on main, run **Private Hostinger runtime images** manually with publishing enabled. This publishes private runtime packages and does not deploy the site. Check publication records for all targets. The branch verification job alone cannot supply a published digest.
3. Inspect the `mongodb-review` artifact and its corresponding publication record. Review `mongodb.patch` on a separate branch against the same source revision. Only the image pins for `mongo` and `mongo-init` should change, both to the same verified private registry digest. Stop if evidence is missing, the patch is stale or the images differ. Run the entire security suite again on that revision. Any failed gate blocks rollout.
4. The [automated recovery drill](../deployment/ci-recovery-drill.sh) uses disposable databases. It checks encrypted backup integrity, oplog replay into a second database, pre-change values, relationships, a balanced ledger and indexes. It cannot certify production archives, key access, file backups or the recovery time for a real deployment.
5. Before any authorized rollout, use the [release checklist](HOSTINGER_DEPLOYMENT.md). Record the last working commit and immutable image references. Confirm a fresh protected database and media backup, independently verify key access, restore into isolated staging and reconcile customers, orders, workshops, uploads and indexes. Rehearse switching back to the previous application revision and check schema compatibility. Record elapsed time and sign-off.
6. Run staging preflight for the exact release revision. Verify real staff and customer sessions, pricing, sandbox payment callbacks, cover checks, mobile layout, language handoff and the approval and withdrawal sequence. Stop on errors or inconsistent data. In an approved rollback window pause writes and use the previously verified application revision if compatible. Restore data only after separate authorization and reconciliation of changes since the snapshot. Never overwrite newer orders or customer work automatically.
