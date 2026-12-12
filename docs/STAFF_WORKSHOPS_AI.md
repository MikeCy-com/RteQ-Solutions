# Staff, workshop invitations and AI settings

## Staff access

1. Sign in as a Super Admin with MFA. Open [Administration → Roles & permissions](/workspace/settings?tab=roles). The previous Integrations link still works.
2. Use a template such as Sales Manager, Marketing, Technician or Finance Manager, or choose **Create custom role**. Give the role a unique key beginning with `custom_`, and names in English and Greek. Check the permissions and confirm the changes before saving. A template starts with the permissions currently allowed for its scope.
3. Choose **Assign roles to people**, search by name or email and select the role. Check the person and the roles being added or removed in the popup. Assignments take effect on confirmation. Ask the staff member to sign in again. Other assigned roles and individual exceptions may also affect access.
4. To change one person's access, use their permissions action under **People & access**. Editing a shared role affects everyone who has it. To retire a custom role, remove its assignments first.

Use Admin for administrators and Accountant Read Only for reporting access. The accountant restriction limits combined access as well. A manager can hold more than one compatible staff role. Use the narrowest appropriate scope. An administrator cannot edit the system-locked roles.

## Existing workshop customer

Open [Customers](/workspace/customers), select the existing record and choose **Workshop access**. This is the customer portal. Dealer relationships and staff access have separate controls.

1. Check the account is active and onboarding is complete. In **Portal settings**, enable the portal and choose the services the workshop may use. Save and return to **Workshop access**.
2. Review **Business account and workshop approval**. Convert to business only if appropriate. Formal business approval requires valid VIES evidence and a verified linked email. If the customer needs to verify email, complete the invitation first.
3. Add or edit the intended contact. Use an email the recipient controls and select **Customer read** plus only the permissions they need. The customer record's email by itself does not create a contact. If the contact already has a login, edit its access instead of inviting it again.
4. Select the contact. **Send invitation** queues a 48-hour single-use link through tested SMTP. **Create invitation link** requires a Super Admin with verified MFA, an HTTPS site and fresh password and MFA confirmation. It creates a one-hour, single-use link without sending an email.
5. For a manual invitation verify the recipient independently. Copy the link within two minutes and deliver it privately to that contact. Treat it as a credential. Clear the clipboard after sharing. The link cannot be recovered from history. Use **Revoke** for a lost link. A replacement cancels an earlier pending direct invitation.
6. The recipient enters the contact email and creates a login or confirms an eligible existing customer login. The same customer record is retained. A manual link does not verify ownership of the email address. New manual users can request verification in their profile.

## AI controls

Open [Administration → Integrations → AI & Knowledge](/workspace/settings?tab=integrations&integration=ai). Check the saved answer mode and approved public article count. An approved article still needs current indexed content to answer a question.

- In approved knowledge mode, answers use matching text with its source. Verify English and Greek examples, similar tool model numbers, and questions without matching evidence.
- To use a model, save the provider details, validate the saved credentials, choose the active provider and enable generation. Validation checks model availability. Test the response separately using a non-sensitive question. Saving the active provider disables generation until validation and reactivation.
- The knowledge switch controls whether approved text can be used when generation is disabled or unavailable at the start of a request. Turn off both switches to disable answers. Provider changes and policy changes are saved separately.
- Never put credentials into articles, chat transcripts or Git. Public answers cannot use a private customer record.

## Request technical support

1. From **Customers → Workshop access**, enable support for the account in **Portal settings**. Edit the workshop contact. Select **Allow reading and submitting support requests**, review permissions and save. This keeps other selected permissions. The workshop must have portal access.
2. In the customer's licences, select the purchased tool and register a support licence with **Technical** coverage, a start date and an end date. A manufacturer update licence, a remote-only licence or a licence without a linked tool cannot unlock a new technical ticket. Review older account-wide agreements before rollout.
3. Customers open **Support → Request support**, select the account if needed, then select their registered device. A masked serial number helps distinguish identical tools. Active coverage opens the form for the subject, priority, vehicle, description and attachments. The server checks again on submission. Sales enquiries remain separate.
4. An expired licence displays a renewal prompt. Missing, suspended and future coverage have separate messages. **Talk to the RTEQ team** opens chat for help. Chat does not grant paid support or renew a licence.

## Communications and live handoff

The customer **RTEQ AI Assistant** menu and the previous **Communications** URL open the same inbox. The website assistant uses the same service. Customers can resume a signed-in chat from history. Guest chats stay separate. Existing portal conversations, the communication timeline and earlier authorised AI conversations remain available to eligible customers.

Choose **Talk to a live agent** before or after a question. First contact requires consent. The team receives the existing chat in **Communications → Website live chat**. The assistant stops answering while an agent is requested or replying. Availability depends on staffing. Personal and pending business accounts can chat without gaining access to workshop data.

## Learning controls for Super Admin

In **Administration → Integrations → AI & Knowledge**, review the saved mode and the links for the live inbox and knowledge base. In **Assistant learning**, select the sources you want and save with your password and MFA. Both new options start off.

- **Published website FAQs** checks the current published page sections for an unambiguous question in the same language. Draft edits are excluded. Review FAQ wording before enabling. The existing public knowledge and shop lookups also use current published information.
- **Prioritise public articles** improves the order of already relevant articles when technicians or administrators share an RTEQ knowledge link or quote a substantial approved passage in live chat, portal messages or customer-facing ticket replies. New facts still need a reviewed public article. Internal notes, private replies and customer records are never added to public training text. The model weights do not change.
- The most recent 200 matches retain only a content fingerprint and channel. Changed or withdrawn articles lose their previous influence. Disable ranking to pause collection and use, or select **Clear ranking history on save** to forget the matches.
- Test both languages, an unclear question, a request for technical work and an explicit live handoff before rollout. Keep technician procedures and administration material out of public content.

## Confirming edits as Super Admin

Choose Save, Submit for review or Publish, then check the action in the popup. Cancel leaves the editor open without sending the change. On the website, save outstanding edits before submitting or publishing. A draft still needs its own publication step.

Routine product, website, shop, knowledge, customer record, role and support routing edits use confirmation. Where an audit reason is required, the interface records the action and available revision automatically. Other roles keep their existing requirements. Permanent product deletion still requires the exact SKU and a reason. Role archiving, financial adjustments and security exceptions retain their separate checks.

## Recovering interrupted edits

Product forms, the website editor, content entries (including event schedules) and shop presentation save a private recovery copy on the server after a 1.2 second pause in typing. Wait for the saved time before closing the form. A disconnected browser, a change still in progress or an oversized form may prevent recovery. Save manually if the warning appears. This does not store drafts in browser storage.

Reopen the same item with the same account and permissions. For a new unsaved item, choose Add in the same section. Each editor has one new-item slot per account. Choose **Compare** to inspect the copy, then **Recover** to put it back in the form or **Discard copy** to remove it. Only an explicit save writes an editorial draft. If another revision has been saved, use the comparison to transfer the changes you want. A stale copy cannot replace the newer revision with one click.

Copies expire seven days after the last automatic write. A successful manual save clears the recovery copy for that editing session. Unread copies are preserved until discarded or expired. No publication, approval, invitation or other business operation runs as part of recovery.

## Checking products and comparing versions

Open **Shop → Products**, edit a product and expand **Publishing checklist**. Check both English and Greek content, image descriptions, SEO, pricing and catalogue classification. The same list appears before individual and bulk publication. A missing photo or incomplete SEO is advisory. The server still makes the publication decision.

For licence products select the definition in the product form. Under **Eligible customer tools**, select compatible products. In **Shop → Licences → Licence definitions**, check that each active definition allows the selected catalogue products. Match the support coverage on both sides. Customer-only support does not need a device selection.

Open **History** on a product, website, content entry or shop presentation. Select two versions using **Before** and **After**. Website history shows prior live versions captured when publishing. Product and content history uses recorded revisions. Comparing versions never restores them.

## Super Admin dashboard

Sign in with MFA and open the staff dashboard. **Approvals and drafts** links to pending registrations, the website, content awaiting review and product drafts. A product draft may still need work. **System health** reports service checks, error counters and processing queues. Open **Review operational alerts** for investigation. Missing or stale results are marked explicitly.

## Staging checks before rollout

For installations with a restricted database role, include the dedicated `editor_recovery` collection in the reviewed database inventory with ordinary document and index privileges. The expiry index is created on first write. Verify read, write, expiry, revision conflict and deletion in staging. No broader database role is needed. A recovery copy has a 768 KiB application limit and is never a substitute for backups. Verify both language views with a Super Admin and an editor with restricted permissions.
